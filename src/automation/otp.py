"""OTP fetching from Gmail via IMAP"""

import asyncio
import email
import re
from datetime import datetime, timedelta
from typing import Optional

import aioimaplib
import structlog
from bs4 import BeautifulSoup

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
            # Fallback: return as-is
            return html

    @staticmethod
    def find_otp_in_text(text: str) -> Optional[str]:
        """
        Find OTP using regex patterns.
        Returns first match or None.
        """
        # Pattern 1: "OTP is: XXXXXX" or "OTP: XXXXXX"
        pattern1 = r"(?:OTP\s*(?:is|:)?\s*:?\s*)(\d{6})"
        match = re.search(pattern1, text, re.IGNORECASE)
        if match:
            return match.group(1)

        # Pattern 2: "Your OTP is XXXXXX"
        pattern2 = r"(?:Your\s+OTP\s+is\s+)(\d{6})"
        match = re.search(pattern2, text, re.IGNORECASE)
        if match:
            return match.group(1)

        # Pattern 3: 6-digit number in isolation (surrounded by whitespace or punctuation)
        pattern3 = r"(?:^|\s|>|:)(\d{6})(?:\s|<|$|\.|,|;|!)"
        match = re.search(pattern3, text)
        if match:
            return match.group(1)

        # Pattern 4: Any 6 consecutive digits (fallback)
        pattern4 = r"(\d{6})"
        match = re.search(pattern4, text)
        if match:
            return match.group(1)

        return None

    @staticmethod
    def validate_otp(otp: str) -> bool:
        """
        Validate OTP format.
        - Must be 6 digits
        - All numeric
        """
        if not otp:
            return False
        if len(otp) != 6:
            return False
        if not otp.isdigit():
            return False
        return True


# ============================================================================
# Email Pool
# ============================================================================


class EmailPool:
    """
    Simple email address pool for consumer registration.
    For now, use pattern: msedcl_{consumer_id}@yourdomain.com
    With catch-all, all emails arrive in same inbox.
    """

    def __init__(self, domain: str):
        self.domain = domain

    def get_email_for_consumer(self, consumer_id: str) -> str:
        """Generate email address for consumer"""
        # Format: msedcl_{consumer_id}@domain.com
        return f"msedcl_{consumer_id}@{self.domain}"

    def extract_consumer_id(self, email: str) -> Optional[str]:
        """Extract consumer ID from email address"""
        try:
            # Extract from pattern: msedcl_{consumer_id}@domain.com
            pattern = r"msedcl_([^@]+)@"
            match = re.search(pattern, email)
            if match:
                return match.group(1)
            return None
        except Exception:
            return None


# ============================================================================
# OTP Fetcher
# ============================================================================


class OTPFetcher:
    """
    Fetches OTP from Gmail via IMAP.
    Polls inbox for MSEDCL OTP emails.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.log = structlog.get_logger(__name__)

        # Validate required settings
        if not settings.GMAIL_USERNAME:
            raise OTPError("GMAIL_USERNAME is required")
        if not settings.GMAIL_APP_PASSWORD:
            raise OTPError("GMAIL_APP_PASSWORD is required")

    async def fetch_otp(
        self,
        target_email: str,
        timeout_seconds: int = 90,
        poll_interval: int = 5,
    ) -> str:
        """
        Fetch OTP for target email address.

        Args:
            target_email: The email address OTP was sent to
            timeout_seconds: Max time to wait for OTP
            poll_interval: Seconds between IMAP checks

        Flow:
        1. Connect to Gmail IMAP
        2. Poll for recent emails to target_email
        3. Filter by sender (MSEDCL) and recency (< 5 minutes)
        4. Extract OTP from email body
        5. Return OTP string

        Raises: OTPError on timeout or extraction failure
        """
        self.log.info(
            "Starting OTP fetch",
            target_email=target_email,
            timeout_seconds=timeout_seconds,
            poll_interval=poll_interval,
        )

        start_time = datetime.now()
        since_time = start_time - timedelta(minutes=5)  # Look back 5 minutes

        imap = None
        try:
            # Connect to IMAP
            imap = await self._connect_imap()

            # Poll for OTP email
            while True:
                elapsed = (datetime.now() - start_time).total_seconds()
                if elapsed >= timeout_seconds:
                    raise OTPError(
                        f"Timeout waiting for OTP email after {timeout_seconds} seconds"
                    )

                self.log.debug(
                    "Polling for OTP email",
                    elapsed_seconds=elapsed,
                    target_email=target_email,
                )

                # Search for OTP emails
                uids = await self._search_otp_email(imap, target_email, since_time)

                if uids:
                    self.log.info("Found OTP email(s)", count=len(uids), uids=uids)

                    # Try each email until we find an OTP
                    for uid in uids:
                        try:
                            # Fetch email body
                            email_body = await self._fetch_email_body(imap, uid)
                            self.log.debug(
                                "Fetched email body", uid=uid, length=len(email_body)
                            )

                            # Extract OTP
                            otp = self._extract_otp(email_body)
                            if otp:
                                self.log.info(
                                    "OTP extracted successfully", otp=otp, uid=uid
                                )

                                # Mark as read
                                await self._mark_as_read(imap, uid)

                                return otp
                            else:
                                self.log.warning(
                                    "Could not extract OTP from email", uid=uid
                                )

                        except Exception as e:
                            self.log.warning(
                                "Error processing email",
                                uid=uid,
                                error=str(e),
                                exc_info=True,
                            )
                            continue

                # Wait before next poll
                await asyncio.sleep(poll_interval)

        except OTPError:
            raise
        except Exception as e:
            self.log.error("Error fetching OTP", error=str(e), exc_info=True)
            raise OTPError(f"Failed to fetch OTP: {str(e)}")
        finally:
            # Clean up IMAP connection
            if imap:
                try:
                    await imap.logout()
                    self.log.debug("IMAP connection closed")
                except Exception as e:
                    self.log.warning("Error closing IMAP connection", error=str(e))

    async def _connect_imap(self) -> aioimaplib.IMAP4_SSL:
        """
        Connect and authenticate to Gmail IMAP.

        Server: imap.gmail.com
        Port: 993
        Auth: email + app password
        """
        try:
            self.log.debug(
                "Connecting to Gmail IMAP",
                host=self.settings.GMAIL_IMAP_HOST,
                port=self.settings.GMAIL_IMAP_PORT,
            )

            imap = aioimaplib.IMAP4_SSL(
                host=self.settings.GMAIL_IMAP_HOST,
                port=self.settings.GMAIL_IMAP_PORT,
            )

            # Wait for greeting
            await imap.wait_hello_from_server()

            # Login
            await imap.login(
                self.settings.GMAIL_USERNAME, self.settings.GMAIL_APP_PASSWORD
            )

            # Select INBOX
            await imap.select("INBOX")

            self.log.info("Connected to Gmail IMAP successfully")
            return imap

        except Exception as e:
            self.log.error(
                "Failed to connect to Gmail IMAP", error=str(e), exc_info=True
            )
            raise OTPError(f"Failed to connect to Gmail IMAP: {str(e)}")

    async def _search_otp_email(
        self,
        imap: aioimaplib.IMAP4_SSL,
        target_email: str,
        since_time: datetime,
    ) -> list[int]:
        """
        Search for OTP emails.

        Search criteria:
        - TO: target_email (if using catch-all) OR in INBOX
        - FROM: contains 'msedcl' or known sender
        - SINCE: since_time
        - UNSEEN: only unread emails

        Returns: list of email UIDs
        """
        try:
            # Format date for IMAP search (format: DD-MMM-YYYY)
            since_date = since_time.strftime("%d-%b-%Y")

            # Build search criteria
            # Search for unread emails since the specified date
            # FROM contains 'msedcl' (case-insensitive)
            # TO contains target_email (for catch-all scenarios)
            search_criteria = [
                "UNSEEN",  # Only unread emails
                f'SINCE "{since_date}"',  # Since date
                'FROM "msedcl"',  # From MSEDCL (case-insensitive search)
            ]

            # If target_email is specified and not a catch-all, add TO criteria
            # For catch-all, all emails go to the same inbox, so we don't need TO filter
            # But we can still add it if needed
            if target_email and "@" in target_email:
                # Extract local part for search (Gmail search is flexible)
                search_criteria.append(f'TO "{target_email}"')

            search_query = " ".join(search_criteria)

            self.log.debug("Searching for OTP emails", query=search_query)

            # Execute UID search to get UIDs directly
            typ, data = await imap.uid("search", None, search_query)

            if typ != "OK":
                self.log.warning("IMAP search failed", response=typ)
                return []

            # Parse UIDs
            if not data or not data[0]:
                self.log.debug("No emails found matching criteria")
                return []

            # UID search returns bytes, need to decode
            uids_str = data[0].decode() if isinstance(data[0], bytes) else data[0]
            uids = [int(uid) for uid in uids_str.split() if uid.isdigit()]

            self.log.debug(
                "Found email UIDs", count=len(uids), uids=uids[:10]
            )  # Log first 10

            return uids

        except Exception as e:
            self.log.error(
                "Error searching for OTP emails", error=str(e), exc_info=True
            )
            return []

    async def _fetch_email_body(
        self,
        imap: aioimaplib.IMAP4_SSL,
        uid: int,
    ) -> str:
        """
        Fetch email body text.
        Handle multipart emails, extract text/plain or text/html.
        """
        try:
            self.log.debug("Fetching email body", uid=uid)

            # Fetch email by UID
            typ, data = await imap.uid("fetch", str(uid), "(RFC822)")

            if typ != "OK" or not data or not data[0]:
                raise OTPError(f"Failed to fetch email UID {uid}")

            # Parse email
            email_body_bytes = data[0][1]
            msg = email.message_from_bytes(email_body_bytes)

            # Extract body
            body_text = ""
            body_html = ""

            if msg.is_multipart():
                # Handle multipart emails
                for part in msg.walk():
                    content_type = part.get_content_type()
                    content_disposition = str(part.get("Content-Disposition", ""))

                    # Skip attachments
                    if "attachment" in content_disposition:
                        continue

                    if content_type == "text/plain":
                        payload = part.get_payload(decode=True)
                        if payload:
                            # Decode charset
                            charset = part.get_content_charset() or "utf-8"
                            body_text = payload.decode(charset, errors="ignore")
                    elif content_type == "text/html":
                        payload = part.get_payload(decode=True)
                        if payload:
                            charset = part.get_content_charset() or "utf-8"
                            body_html = payload.decode(charset, errors="ignore")
            else:
                # Single part email
                content_type = msg.get_content_type()
                payload = msg.get_payload(decode=True)
                if payload:
                    charset = msg.get_content_charset() or "utf-8"
                    if content_type == "text/html":
                        body_html = payload.decode(charset, errors="ignore")
                    else:
                        body_text = payload.decode(charset, errors="ignore")

            # Prefer plain text, fallback to HTML
            if body_text:
                self.log.debug("Using plain text body", uid=uid, length=len(body_text))
                return body_text
            elif body_html:
                self.log.debug(
                    "Using HTML body, parsing", uid=uid, length=len(body_html)
                )
                return OTPEmailParser.parse_html_body(body_html)
            else:
                raise OTPError(f"No text content found in email UID {uid}")

        except Exception as e:
            self.log.error(
                "Error fetching email body", uid=uid, error=str(e), exc_info=True
            )
            raise OTPError(f"Failed to fetch email body: {str(e)}")

    def _extract_otp(self, email_body: str) -> Optional[str]:
        """
        Extract OTP from email body.

        Patterns to try:
        1. "OTP is: XXXXXX" or "OTP: XXXXXX"
        2. "Your OTP is XXXXXX"
        3. 6-digit number in isolation
        4. Any 6 consecutive digits

        Returns: OTP string or None if not found
        """
        try:
            self.log.debug(
                "Extracting OTP from email body", body_length=len(email_body)
            )

            # Use OTPEmailParser to find OTP
            otp = OTPEmailParser.find_otp_in_text(email_body)

            if otp:
                # Validate OTP format
                if OTPEmailParser.validate_otp(otp):
                    self.log.debug("OTP extracted and validated", otp=otp)
                    return otp
                else:
                    self.log.warning("Extracted OTP failed validation", otp=otp)
                    return None
            else:
                self.log.warning("No OTP found in email body")
                return None

        except Exception as e:
            self.log.error("Error extracting OTP", error=str(e), exc_info=True)
            return None

    async def _mark_as_read(
        self,
        imap: aioimaplib.IMAP4_SSL,
        uid: int,
    ) -> None:
        """Mark email as read to avoid reprocessing"""
        try:
            self.log.debug("Marking email as read", uid=uid)

            # Store flags: add \Seen flag
            typ, data = await imap.uid("store", str(uid), "+FLAGS", "(\\Seen)")

            if typ != "OK":
                self.log.warning("Failed to mark email as read", uid=uid, response=typ)
            else:
                self.log.debug("Email marked as read", uid=uid)

        except Exception as e:
            self.log.warning(
                "Error marking email as read", uid=uid, error=str(e), exc_info=True
            )
            # Don't raise - this is not critical
