"""OTP fetching from Gmail via IMAP using imap_tools library."""

import asyncio
import re
import time
from datetime import datetime, timedelta
from typing import Optional, Set

import structlog
from bs4 import BeautifulSoup
from imap_tools.errors import MailboxLogoutError
from imap_tools.mailbox import MailBox
from imap_tools.query import AND

from src.automation.email_pool import EmailCredential, get_email_pool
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
            for script in soup(["script", "style"]):
                script.decompose()
            text = soup.get_text()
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

        # Pattern 3: 4-7 digit number in isolation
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
        """Validate OTP format: 4-7 digits, all numeric."""
        if not otp:
            return False
        if len(otp) < 4 or len(otp) > 7:
            return False
        if not otp.isdigit():
            return False
        return True

    @staticmethod
    def get_email_body(msg) -> str:
        """Extract plain text body from email message."""
        body = ""
        if msg.text:
            body = msg.text
        elif msg.html:
            body = OTPEmailParser.parse_html_body(msg.html)
        return body


# ============================================================================
# OTP Fetcher
# ============================================================================


class OTPFetcher:
    """
    Fetches OTP from Gmail via IMAP using imap_tools.

    Best practices (Dec 2025):
    - Use message UID tracking to avoid reprocessing same emails
    - Simple subject-based filtering (no complex timestamp math)
    - Mark emails as read after successful OTP extraction
    - Configurable timeout and retry logic
    """

    # Track processed email UIDs to avoid duplicates across attempts
    _processed_uids: Set[str] = set()

    def __init__(self, settings: Settings):
        self.settings = settings
        self.log = structlog.get_logger(__name__)
        self._email_pool = get_email_pool()

        if self._email_pool.is_empty and not settings.GMAIL_ACCOUNT:
            self.log.warning(
                "No email credentials configured. Set EMAIL_POOL or GMAIL_ACCOUNT/GMAIL_APP_PASSWORD"
            )

    def get_next_email(self) -> str:
        """Get next email from pool for OTP registration (round-robin)."""
        credential = self._email_pool.get_next()
        if credential:
            return credential.email
        return self.settings.GMAIL_ACCOUNT

    def _get_credentials(self, email: Optional[str] = None) -> EmailCredential:
        """Get credentials for a specific email or from pool."""
        if email:
            credential = self._email_pool.get_by_email(email)
            if credential:
                return credential

        credential = self._email_pool.get_next()
        if credential:
            return credential

        return EmailCredential(
            email=self.settings.GMAIL_ACCOUNT,
            app_password=self.settings.GMAIL_APP_PASSWORD,
        )

    def clear_processed_uids(self) -> None:
        """Clear the processed UIDs cache. Call before starting a new registration flow."""
        self._processed_uids.clear()
        self.log.debug("Cleared processed email UIDs cache")

    async def fetch_otp(
        self,
        target_email: str,
        timeout_seconds: int = 90,
        poll_interval: int = 5,
        after_timestamp: Optional[float] = None,
        subject_filter: str = "Registration",
    ) -> str:
        """
        Fetch OTP for target email address using IMAP polling.

        Args:
            target_email: The email address OTP was sent to
            timeout_seconds: Max time to wait for OTP (default 90s)
            poll_interval: Seconds between IMAP checks (default 5s)
            after_timestamp: Only fetch emails after this Unix timestamp (optional)
            subject_filter: Filter emails by subject containing this text

        Returns:
            OTP string

        Raises:
            OTPError: On timeout or extraction failure
        """
        self.log.info(
            "Fetching OTP from email",
            email=target_email,
            timeout=timeout_seconds,
            subject_filter=subject_filter,
        )

        try:
            otp = await asyncio.to_thread(
                self._fetch_otp_sync,
                target_email,
                timeout_seconds,
                poll_interval,
                after_timestamp,
                subject_filter,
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
        timeout_seconds: int,
        poll_interval: int,
        after_timestamp: Optional[float],
        subject_filter: str,
    ) -> str:
        """
        Synchronous OTP fetching with UID-based deduplication.

        Strategy:
        1. Search for unread emails from MSEDCL sender
        2. Filter by subject containing subject_filter text
        3. Skip already-processed UIDs
        4. Extract OTP from newest matching email
        5. Mark email as read after successful extraction
        """
        start_time = time.time()
        end_time = start_time + timeout_seconds
        attempt = 0

        credential = self._get_credentials(target_email)

        # Calculate search date (look back 10 minutes max)
        search_since = datetime.now() - timedelta(minutes=10)

        while time.time() < end_time:
            attempt += 1
            mailbox = None

            try:
                self.log.debug(f"IMAP attempt #{attempt}", email=credential.email)

                mailbox = MailBox(self.settings.GMAIL_IMAP_HOST).login(
                    credential.email, credential.app_password
                )

                # Search for unread emails from MSEDCL
                search_criteria = AND(
                    seen=False,
                    date_gte=search_since.date(),
                    from_="wsshelpdesk@mahadiscom.in",
                )

                messages = list(mailbox.fetch(search_criteria, mark_seen=False))

                if not messages:
                    self.log.debug("No unread emails found, waiting...")
                    mailbox.logout()
                    time.sleep(poll_interval)
                    continue

                self.log.debug(f"Found {len(messages)} unread emails")

                # Process newest first (reversed)
                for msg in reversed(messages):
                    # Skip already processed emails (by UID)
                    msg_uid = str(msg.uid)
                    if msg_uid in self._processed_uids:
                        self.log.debug(
                            f"Skipping already processed email UID={msg_uid}"
                        )
                        continue

                    # Filter by subject
                    if (
                        subject_filter
                        and subject_filter.lower() not in msg.subject.lower()
                    ):
                        self.log.debug(
                            f"Skipping email - subject doesn't match filter",
                            subject=msg.subject,
                            filter=subject_filter,
                        )
                        continue

                    # Optional: filter by timestamp
                    if after_timestamp and msg.date:
                        email_ts = msg.date.timestamp()
                        # Use 5-second buffer for email delivery delays
                        if email_ts < (after_timestamp - 5):
                            self.log.debug(
                                "Skipping old email",
                                email_ts=email_ts,
                                cutoff=after_timestamp - 5,
                            )
                            continue

                    # Try to extract OTP
                    otp = self._extract_otp_from_email(msg)

                    if otp:
                        # Mark as processed
                        self._processed_uids.add(msg_uid)

                        # Mark email as read using flag method
                        try:
                            from imap_tools import MailMessageFlags

                            mailbox.flag(msg.uid, MailMessageFlags.SEEN, True)
                            self.log.debug(f"Marked email as read UID={msg_uid}")
                        except Exception as e:
                            self.log.debug(f"Could not mark email as read: {e}")

                        self.log.info(
                            "OTP extracted successfully",
                            otp=otp,
                            subject=msg.subject,
                            uid=msg_uid,
                        )
                        mailbox.logout()
                        return otp
                    else:
                        # Mark as processed even if no OTP (avoid re-checking)
                        self._processed_uids.add(msg_uid)

                self.log.debug("No OTP found in batch, waiting...")
                mailbox.logout()
                time.sleep(poll_interval)

            except Exception as e:
                self.log.warning(
                    "Error during IMAP operation",
                    attempt=attempt,
                    error=str(e),
                )
                if mailbox:
                    try:
                        mailbox.logout()
                    except MailboxLogoutError:
                        pass
                time.sleep(poll_interval)

        self.log.error(f"OTP not found after {attempt} attempts in {timeout_seconds}s")
        raise OTPError(f"Timeout waiting for OTP email after {timeout_seconds} seconds")

    def _extract_otp_from_email(self, msg) -> Optional[str]:
        """Extract OTP from a single email message."""
        try:
            self.log.debug(
                "Processing email",
                sender=msg.from_,
                subject=msg.subject,
                date=msg.date.isoformat() if msg.date else None,
                uid=msg.uid,
            )

            body = OTPEmailParser.get_email_body(msg)
            if not body:
                self.log.debug("No email body content found")
                return None

            otp = OTPEmailParser.find_otp_in_text(body)

            if otp and OTPEmailParser.validate_otp(otp):
                self.log.debug("OTP extracted and validated", otp=otp)
                return otp
            elif otp:
                self.log.warning("Extracted OTP failed validation", otp=otp)
            else:
                self.log.debug("No OTP pattern found in email body")

            return None

        except Exception as e:
            self.log.warning("Error processing email", error=str(e))
            return None
