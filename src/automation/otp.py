"""OTP fetching from Gmail via IMAP using imap_tools library."""

import asyncio
import re
import time
from datetime import datetime, timedelta
from typing import Optional

import structlog
from bs4 import BeautifulSoup
from imap_tools.query import AND
from imap_tools.mailbox import MailBox
from imap_tools.errors import MailboxLogoutError

from src.core.config import Settings
from src.utils.exceptions import OTPError

logger = structlog.get_logger()


# ============================================================================
# OTP Email Parser
# ============================================================================


class OTPEmailParser:
    """
    Utility class for parsing OTP emails.
    Handles different email formats from MSEDCL.
    """

    @staticmethod
    def parse_html_body(html: str) -> str:
        """Extract text from HTML email body"""
        try:
            soup = BeautifulSoup(html, "html.parser")
            # Remove script and style elements
            for script in soup(["script", "style"]):
                script.decompose()
            # Get text
            text = soup.get_text()
            # Clean up whitespace
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            text = " ".join(chunk for chunk in chunks if chunk)
            return text
        except Exception as e:
            logger.warning("Failed to parse HTML email body", error=str(e))
            return html

    @staticmethod
    def find_otp_in_text(text: str) -> Optional[str]:
        """
        Find OTP using regex patterns.
        Returns first match or None.
        Supports 4-7 digit OTPs.
        """
        # Pattern 1: "OTP is: XXXXXX" or "OTP: XXXXXX" (4-7 digits)
        pattern1 = r"(?:OTP\s*(?:is|:)?\s*:?\s*)(\d{4,7})"
        match = re.search(pattern1, text, re.IGNORECASE)
        if match:
            return match.group(1)

        # Pattern 2: "Your OTP is XXXXXX" (4-7 digits)
        pattern2 = r"(?:Your\s+OTP\s+is\s+)(\d{4,7})"
        match = re.search(pattern2, text, re.IGNORECASE)
        if match:
            return match.group(1)

        # Pattern 3: 4-7 digit number in isolation (surrounded by whitespace or punctuation)
        pattern3 = r"(?:^|\s|>|:)(\d{4,7})(?:\s|<|$|\.|,|;|!)"
        match = re.search(pattern3, text)
        if match:
            return match.group(1)

        # Pattern 4: Any 4-7 consecutive digits (fallback)
        pattern4 = r"(\d{4,7})"
        match = re.search(pattern4, text)
        if match:
            return match.group(1)

        return None

    @staticmethod
    def validate_otp(otp: str) -> bool:
        """
        Validate OTP format.
        - Must be 4-7 digits
        - All numeric
        """
        if not otp:
            return False
        if len(otp) < 4 or len(otp) > 7:
            return False
        if not otp.isdigit():
            return False
        return True

    @staticmethod
    def get_email_body(msg) -> str:
        """
        Extract plain text body from email message.
        Handles both multipart and plain text emails.

        Args:
            msg: Email message object from imap_tools

        Returns:
            Email body as string
        """
        body = ""

        # Try to get plain text first
        if msg.text:
            body = msg.text
        # Fallback to HTML
        elif msg.html:
            body = OTPEmailParser.parse_html_body(msg.html)

        return body


# ============================================================================
# OTP Fetcher
# ============================================================================


class OTPFetcher:
    """
    Fetches OTP from Gmail via IMAP using imap_tools.
    Polls inbox for MSEDCL OTP emails.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.log = structlog.get_logger(__name__)

        # Validate required settings
        if not settings.GMAIL_ACCOUNT:
            raise OTPError("GMAIL_ACCOUNT is required")
        if not settings.GMAIL_APP_PASSWORD:
            raise OTPError("GMAIL_APP_PASSWORD is required")

    async def fetch_otp(
        self,
        target_email: str,
        timeout_seconds: int = 90,
        poll_interval: int = 5,
        after_timestamp: Optional[float] = None,
    ) -> str:
        """
        Fetch OTP for target email address using IMAP polling.

        Args:
            target_email: The email address OTP was sent to
            timeout_seconds: Max time to wait for OTP
            poll_interval: Seconds between IMAP checks
            after_timestamp: Only fetch emails received after this Unix timestamp (optional)

        Flow:
        1. Connect to Gmail IMAP
        2. Poll inbox periodically for new OTP emails
        3. Extract OTP from email body
        4. Return OTP string

        Raises: OTPError on timeout or extraction failure
        """

        start_time = datetime.now() - timedelta(seconds=15)

        # Use provided timestamp or default to 5 minutes ago
        if after_timestamp:
            since_time = datetime.fromtimestamp(after_timestamp)
            self.log.info(
                "Using exact timestamp filtering",
                after_timestamp=after_timestamp,
                since_time=since_time.isoformat(),
            )
        else:
            since_time = start_time - timedelta(minutes=5)  # Look back 5 minutes
            self.log.debug("Using default 5-minute lookback window")

        try:
            # Use polling to fetch OTP
            self.log.info("Using IMAP polling for OTP detection")
            otp = await asyncio.to_thread(
                self._fetch_otp_sync,
                target_email,
                since_time,
                timeout_seconds,
                poll_interval,
                after_timestamp,
            )
            return otp

        except OTPError:
            raise
        except Exception as e:
            self.log.error("Error fetching OTP", error=str(e), exc_info=True)
            raise OTPError(f"Failed to fetch OTP: {str(e)}")

    def _fetch_otp_sync(
        self,
        target_email: str,
        since_time: datetime,
        timeout_seconds: int,
        poll_interval: int,
        after_timestamp: Optional[float],
    ) -> str:
        """
        Synchronous OTP fetching implementation.
        Uses imap_tools for reliable IMAP operations.

        Args:
            target_email: Target email address
            since_time: Minimum date to search from
            timeout_seconds: Max time to wait
            poll_interval: Seconds between polls
            after_timestamp: Unix timestamp for filtering

        Returns:
            OTP string

        Raises: OTPError on timeout
        """
        start_time = time.time()
        end_time = start_time + timeout_seconds
        attempt = 0

        while time.time() < end_time:
            attempt += 1
            mailbox = None

            try:
                self.log.debug(f"IMAP attempt #{attempt}")

                # Connect to Gmail IMAP
                mailbox = MailBox(self.settings.GMAIL_IMAP_HOST).login(
                    self.settings.GMAIL_ACCOUNT, self.settings.GMAIL_APP_PASSWORD
                )

                # Search for unread emails from MSEDCL since the specified date
                search_criteria = AND(
                    seen=False,
                    date_gte=since_time.date(),
                    from_="wsshelpdesk@mahadiscom.in",
                )

                self.log.debug(
                    "Searching for OTP emails from wsshelpdesk@mahadiscom.in",
                    since_date=since_time.date().isoformat(),
                )

                # Fetch emails (newest first by default)
                messages = list(mailbox.fetch(search_criteria, mark_seen=False))

                if not messages:
                    self.log.debug("No unread emails found, retrying...")
                    mailbox.logout()
                    time.sleep(poll_interval)
                    continue

                self.log.debug(f"Found {len(messages)} unread emails, checking...")

                # Process emails in reverse order (newest first)
                for msg in reversed(messages):
                    otp = self._extract_otp_from_email(
                        msg, target_email, after_timestamp
                    )
                    if otp:
                        self.log.info(
                            "OTP extracted successfully",
                            otp=otp,
                            sender=msg.from_,
                        )
                        mailbox.logout()
                        return otp

                self.log.debug("No OTP found in batch, retrying...")
                mailbox.logout()
                time.sleep(poll_interval)

            except Exception as e:
                self.log.warning(
                    "Error during IMAP operation",
                    attempt=attempt,
                    error=str(e),
                    exc_info=True,
                )
                if mailbox:
                    try:
                        mailbox.logout()
                    except MailboxLogoutError:
                        pass
                time.sleep(poll_interval)

        self.log.warning(
            f"OTP not found after {attempt} attempts in {timeout_seconds}s"
        )
        raise OTPError(f"Timeout waiting for OTP email after {timeout_seconds} seconds")

    def _extract_otp_from_email(
        self,
        msg,
        target_email: str,
        after_timestamp: Optional[float] = None,
    ) -> Optional[str]:
        """
        Extract OTP from a single email message.

        Args:
            msg: Email message object from imap_tools
            target_email: Expected recipient email
            after_timestamp: Only return OTP if email is after this Unix timestamp

        Returns:
            OTP string or None if not found
        """
        try:
            sender = msg.from_
            subject = msg.subject

            self.log.debug(
                "Processing email",
                sender=sender,
                subject=subject,
                date=msg.date.isoformat() if msg.date else None,
            )

            # Apply timestamp filtering if specified
            if after_timestamp and msg.date:
                email_timestamp = msg.date.timestamp()

                # Add 2-second buffer to account for timestamp precision differences
                # (email timestamps are often rounded to seconds, while our cutoff has milliseconds)
                buffer_seconds = 2
                adjusted_cutoff = after_timestamp - buffer_seconds

                # Skip emails that are older than the cutoff timestamp (with buffer)
                if email_timestamp < adjusted_cutoff:
                    self.log.debug(
                        "Skipping old email",
                        email_timestamp=email_timestamp,
                        after_timestamp=after_timestamp,
                        adjusted_cutoff=adjusted_cutoff,
                        difference_seconds=after_timestamp - email_timestamp,
                    )
                    return None

            # Extract email body
            body = OTPEmailParser.get_email_body(msg)

            if not body:
                self.log.debug("No email body content found")
                return None

            # Extract OTP
            otp = OTPEmailParser.find_otp_in_text(body)

            if otp:
                # Validate OTP format
                if OTPEmailParser.validate_otp(otp):
                    self.log.debug(
                        "OTP extracted and validated",
                        otp=otp,
                        sender=sender,
                        subject=subject,
                    )
                    return otp
                else:
                    self.log.warning("Extracted OTP failed validation", otp=otp)
                    return None
            else:
                self.log.debug("No OTP pattern found in email body")
                return None

        except Exception as e:
            self.log.warning(
                "Error processing email",
                error=str(e),
                exc_info=True,
            )
            return None
