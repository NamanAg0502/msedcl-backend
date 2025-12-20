"""OTP Service with IMAP IDLE push notifications.

Features:
- UIDNEXT watermark for instant mailbox state capture
- Persistent IMAP connection
- IMAP IDLE for push notifications
- Async implementation with aioimaplib
"""

import asyncio
import re
import ssl
from enum import Enum
from typing import Optional

import structlog
from bs4 import BeautifulSoup

from src.automation.email_pool import EmailCredential, get_email_pool
from src.core.config import Settings
from src.utils.exceptions import OTPError

logger = structlog.get_logger(__name__)


class OTPType(Enum):
    """OTP types with their corresponding email subject filters."""

    REGISTRATION = "Registration"
    LOGIN = "Login OTP"

    @property
    def subject_filter(self) -> str:
        """Get the subject filter string for this OTP type."""
        return self.value


class OTPEmailParser:
    """Utility class for parsing OTP emails."""

    @staticmethod
    def parse_html_body(html: str) -> str:
        """Extract text from HTML email body."""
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
        """Find OTP using regex patterns. Returns first match or None."""
        patterns = [
            r"(?:OTP\s*(?:is|:)?\s*:?\s*)(\d{4,7})",
            r"(?:Your\s+OTP\s+is\s+)(\d{4,7})",
            r"(?:^|\s|>|:)(\d{4,7})(?:\s|<|$|\.|,|;|!)",
            r"(\d{4,7})",
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1)
        return None

    @staticmethod
    def validate_otp(otp: str) -> bool:
        """Validate OTP format: 4-7 digits, all numeric."""
        return bool(otp and 4 <= len(otp) <= 7 and otp.isdigit())


class OTPService:
    """
    OTP service with persistent connection and IMAP IDLE.

    Usage:
        service = OTPService(settings)
        await service.connect(email)

        # Before clicking Generate OTP
        await service.mark_watermark()

        # After clicking Generate OTP
        otp = await service.wait_for_otp(OTPType.REGISTRATION)

        # When done
        await service.disconnect()
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.log = structlog.get_logger(__name__)
        self._email_pool = get_email_pool()

        # Connection state
        self._imap = None
        self._connected = False
        self._current_email = None
        self._watermark = 0  # UIDNEXT value

        # MSEDCL sender
        self._sender = "wsshelpdesk@mahadiscom.in"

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

    async def connect(self, email: Optional[str] = None) -> None:
        """
        Establish persistent IMAP connection.

        Call this at workflow start to pre-warm the connection.

        Args:
            email: Email address to connect to (uses pool if not specified)
        """
        if self._connected:
            self.log.debug("Already connected, reusing connection")
            return

        credential = self._get_credentials(email)
        self._current_email = credential.email

        self.log.info("Connecting to IMAP server", email=credential.email)

        try:
            # Import here to avoid issues if aioimaplib not installed
            import aioimaplib

            # Create SSL context for Gmail
            ssl_context = ssl.create_default_context()

            # Connect with SSL (use longer timeout for slow networks)
            self._imap = aioimaplib.IMAP4_SSL(
                host=self.settings.GMAIL_IMAP_HOST,
                port=self.settings.GMAIL_IMAP_PORT,
                ssl_context=ssl_context,
                timeout=30.0,  # Increased from default 10s
            )

            # Wait for connection
            await self._imap.wait_hello_from_server()

            # Login
            response = await self._imap.login(credential.email, credential.app_password)
            if response.result != "OK":
                raise OTPError(f"IMAP login failed: {response}")

            # Select INBOX
            response = await self._imap.select("INBOX")
            if response.result != "OK":
                raise OTPError(f"Failed to select INBOX: {response}")

            self._connected = True
            self.log.info("IMAP connection established", email=credential.email)

        except Exception as e:
            self.log.error("Failed to connect to IMAP", error=str(e))
            self._connected = False
            raise OTPError(f"IMAP connection failed: {str(e)}")

    async def disconnect(self) -> None:
        """Close IMAP connection."""
        if self._imap and self._connected:
            try:
                await self._imap.logout()
                self.log.debug("IMAP connection closed")
            except Exception as e:
                self.log.warning("Error closing IMAP connection", error=str(e))
            finally:
                self._imap = None
                self._connected = False
                self._current_email = None

    async def mark_watermark(self) -> int:
        """
        Record current UIDNEXT as watermark.

        This is instant - no email fetching required.
        Call this BEFORE clicking the Generate OTP button.

        Returns:
            The UIDNEXT value (next UID that will be assigned)
        """
        if not self._connected:
            raise OTPError("Not connected. Call connect() first.")

        try:
            # Get UIDNEXT from STATUS command (instant, no fetch)
            response = await self._imap.status("INBOX", "(UIDNEXT)")

            # Parse UIDNEXT from response like: ('OK', [b'INBOX (UIDNEXT 27156)'])
            for line in response.lines:
                if isinstance(line, bytes):
                    line = line.decode()
                match = re.search(r"UIDNEXT\s+(\d+)", line)
                if match:
                    self._watermark = int(match.group(1))
                    self.log.info("Watermark set", uidnext=self._watermark)
                    return self._watermark

            raise OTPError("Could not parse UIDNEXT from response")

        except Exception as e:
            self.log.error("Failed to get UIDNEXT", error=str(e))
            raise OTPError(f"Failed to mark watermark: {str(e)}")

    async def wait_for_otp(
        self,
        otp_type: OTPType = OTPType.REGISTRATION,
        timeout_seconds: int = 90,
    ) -> str:
        """
        Wait for OTP email using IMAP IDLE (push notification).

        This uses IDLE command to get instant notification when new email arrives,
        instead of polling every N seconds.

        Args:
            otp_type: Type of OTP to fetch (REGISTRATION or LOGIN)
            timeout_seconds: Maximum time to wait for OTP

        Returns:
            OTP string

        Raises:
            OTPError: On timeout or extraction failure
        """
        if not self._connected:
            raise OTPError("Not connected. Call connect() first.")

        subject_filter = otp_type.subject_filter
        self.log.info(
            "Waiting for OTP with IDLE",
            otp_type=otp_type.name,
            subject_filter=subject_filter,
            watermark=self._watermark,
            timeout=timeout_seconds,
        )

        start_time = asyncio.get_event_loop().time()
        end_time = start_time + timeout_seconds

        try:
            while asyncio.get_event_loop().time() < end_time:
                remaining = end_time - asyncio.get_event_loop().time()
                if remaining <= 0:
                    break

                # Check for new emails first (in case already arrived)
                otp = await self._check_new_emails(subject_filter)
                if otp:
                    return otp

                # Enter IDLE mode and wait for push notification
                self.log.debug("Entering IDLE mode")
                idle_timeout = min(29 * 60, remaining)  # Max 29 mins per RFC

                try:
                    # Start IDLE
                    await self._imap.idle_start(timeout=idle_timeout)

                    # Wait for server push (with timeout)
                    wait_timeout = min(30, remaining)  # Check every 30s max

                    try:
                        msg = await asyncio.wait_for(
                            self._imap.wait_server_push(),
                            timeout=wait_timeout,
                        )
                        self.log.debug("IDLE push received", message=str(msg)[:100])
                    except asyncio.TimeoutError:
                        self.log.debug("IDLE wait timeout, will retry")

                    # Exit IDLE mode
                    self._imap.idle_done()
                    await asyncio.sleep(0.1)  # Small delay for IDLE to complete

                except Exception as e:
                    self.log.warning("IDLE error, falling back to poll", error=str(e))
                    try:
                        self._imap.idle_done()
                    except:
                        pass
                    await asyncio.sleep(2)  # Brief wait before retry

            raise OTPError(f"Timeout waiting for OTP after {timeout_seconds}s")

        except OTPError:
            raise
        except Exception as e:
            self.log.error("Error waiting for OTP", error=str(e))
            raise OTPError(f"Failed to wait for OTP: {str(e)}")

    async def _check_new_emails(self, subject_filter: str) -> Optional[str]:
        """
        Check for new emails with UID >= watermark.

        Returns OTP if found, None otherwise.
        """
        try:
            # Search with UID criteria - returns sequence numbers
            # aioimaplib doesn't support uid('search'), so use search with UID criteria
            response = await self._imap.search(
                f'UID {self._watermark}:* FROM "{self._sender}"'
            )

            if response.result != "OK":
                self.log.warning("Search failed", response=response)
                return None

            # Parse sequence numbers from response
            seq_nums = []
            for line in response.lines:
                if isinstance(line, bytes):
                    line = line.decode()
                # Skip status lines like "SEARCH completed"
                if "SEARCH" in line.upper() or "SUCCESS" in line.upper():
                    continue
                seq_nums.extend(s for s in line.split() if s.isdigit())

            if not seq_nums:
                self.log.debug("No new emails found")
                return None

            self.log.debug(f"Found {len(seq_nums)} potential emails", seq_nums=seq_nums)

            # For each sequence number, fetch UID and check if >= watermark
            for seq in reversed(seq_nums):  # Check newest first
                try:
                    # Fetch UID for this sequence number
                    fetch_resp = await self._imap.fetch(seq, "(UID)")
                    if fetch_resp.result != "OK":
                        continue

                    # Parse UID from response like "19245 FETCH (UID 27157)"
                    uid = None
                    for line in fetch_resp.lines:
                        if isinstance(line, bytes):
                            line = line.decode()
                        match = re.search(r"UID\s+(\d+)", line)
                        if match:
                            uid = int(match.group(1))
                            break

                    if uid is None or uid < self._watermark:
                        continue

                    self.log.debug(f"Checking email", seq=seq, uid=uid)

                    # Extract OTP from this email
                    otp = await self._extract_otp_from_seq(seq, subject_filter)
                    if otp:
                        # Mark as read
                        await self._imap.store(seq, "+FLAGS", r"(\Seen)")
                        return otp

                except Exception as e:
                    self.log.warning("Error processing email", seq=seq, error=str(e))
                    continue

            return None

        except Exception as e:
            self.log.warning("Error checking new emails", error=str(e))
            return None

    async def _extract_otp_from_seq(
        self, seq: str, subject_filter: str
    ) -> Optional[str]:
        """
        Fetch email by sequence number and extract OTP if subject matches.
        """
        try:
            # Fetch email headers and body
            response = await self._imap.fetch(seq, "(BODY.PEEK[])")

            if response.result != "OK":
                return None

            # Parse email content
            email_data = None
            for line in response.lines:
                if isinstance(line, (bytes, bytearray)) and len(line) > 100:
                    email_data = line
                    break

            if not email_data:
                return None

            # Parse with email library
            import email

            # Convert bytearray to bytes if needed
            if isinstance(email_data, bytearray):
                email_data = bytes(email_data)

            if isinstance(email_data, bytes):
                msg = email.message_from_bytes(email_data)
            else:
                msg = email.message_from_string(str(email_data))

            # Check subject filter
            subject = msg.get("Subject", "")
            if subject_filter.lower() not in subject.lower():
                self.log.debug(
                    "Subject doesn't match filter",
                    subject=subject,
                    filter=subject_filter,
                )
                return None

            # Extract body
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    content_type = part.get_content_type()
                    if content_type == "text/plain":
                        payload = part.get_payload(decode=True)
                        if payload:
                            body = payload.decode("utf-8", errors="ignore")
                            break
                    elif content_type == "text/html":
                        payload = part.get_payload(decode=True)
                        if payload:
                            body = OTPEmailParser.parse_html_body(
                                payload.decode("utf-8", errors="ignore")
                            )
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    body = payload.decode("utf-8", errors="ignore")

            # Extract OTP
            otp = OTPEmailParser.find_otp_in_text(body)
            if otp and OTPEmailParser.validate_otp(otp):
                self.log.info(
                    "OTP extracted successfully",
                    otp=otp,
                    seq=seq,
                    subject=subject,
                )
                return otp

            return None

        except Exception as e:
            self.log.warning("Error extracting OTP from email", seq=seq, error=str(e))
            return None

    # Convenience methods matching old API
    async def fetch_registration_otp(
        self,
        target_email: str,
        timeout_seconds: int = 90,
    ) -> str:
        """Fetch registration OTP. Connects if not already connected."""
        if not self._connected:
            await self.connect(target_email)
        return await self.wait_for_otp(OTPType.REGISTRATION, timeout_seconds)

    async def fetch_login_otp(
        self,
        target_email: str,
        timeout_seconds: int = 90,
    ) -> str:
        """Fetch login OTP. Connects if not already connected."""
        if not self._connected:
            await self.connect(target_email)
        return await self.wait_for_otp(OTPType.LOGIN, timeout_seconds)


# Singleton instance for reuse across workflows
_otp_service_instance: Optional[OTPService] = None


def get_otp_service(settings: Settings) -> OTPService:
    """Get or create singleton OTPService instance."""
    global _otp_service_instance
    if _otp_service_instance is None:
        _otp_service_instance = OTPService(settings)
    return _otp_service_instance
