"""Email pool manager for round-robin OTP fetching.

Manages a pool of Gmail accounts for distributing OTP requests
to avoid rate limits and improve reliability.
"""

import json
import os
import threading
from dataclasses import dataclass
from typing import List, Optional

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class EmailCredential:
    """Email credential for OTP fetching."""

    email: str
    app_password: str

    def __repr__(self) -> str:
        return f"EmailCredential(email={self.email}, app_password=***)"


class EmailPool:
    """
    Manages a pool of email accounts with round-robin selection.

    Configuration via environment variables:
    - EMAIL_POOL: JSON array of {email, app_password} objects
    - Falls back to GMAIL_ACCOUNT/GMAIL_APP_PASSWORD if EMAIL_POOL not set

    Example EMAIL_POOL format:
    [
        {"email": "account1@gmail.com", "app_password": "xxxx xxxx xxxx xxxx"},
        {"email": "account2@gmail.com", "app_password": "yyyy yyyy yyyy yyyy"}
    ]
    """

    _instance: Optional["EmailPool"] = None
    _lock = threading.Lock()

    def __new__(cls) -> "EmailPool":
        """Singleton pattern for email pool."""
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self.log = logger
        self._credentials: List[EmailCredential] = []
        self._current_index = 0
        self._index_lock = threading.Lock()

        self._load_credentials()
        self._initialized = True

    def _load_credentials(self) -> None:
        """Load email credentials from environment."""
        # Try EMAIL_POOL first (JSON array)
        email_pool_json = os.environ.get("EMAIL_POOL", "")

        if email_pool_json:
            try:
                pool_data = json.loads(email_pool_json)
                for item in pool_data:
                    if "email" in item and "app_password" in item:
                        self._credentials.append(
                            EmailCredential(
                                email=item["email"],
                                app_password=item["app_password"],
                            )
                        )
                self.log.info(
                    "Loaded email pool from EMAIL_POOL",
                    count=len(self._credentials),
                )
            except json.JSONDecodeError as e:
                self.log.error("Failed to parse EMAIL_POOL JSON", error=str(e))

        # Fallback to single account from settings
        if not self._credentials:
            gmail_account = os.environ.get("GMAIL_ACCOUNT", "")
            gmail_password = os.environ.get("GMAIL_APP_PASSWORD", "")

            if gmail_account and gmail_password:
                self._credentials.append(
                    EmailCredential(
                        email=gmail_account,
                        app_password=gmail_password,
                    )
                )
                self.log.info(
                    "Loaded single email from GMAIL_ACCOUNT",
                    email=gmail_account,
                )

        if not self._credentials:
            self.log.warning(
                "No email credentials configured. "
                "Set EMAIL_POOL or GMAIL_ACCOUNT/GMAIL_APP_PASSWORD"
            )

    @property
    def size(self) -> int:
        """Return number of emails in pool."""
        return len(self._credentials)

    @property
    def is_empty(self) -> bool:
        """Check if pool is empty."""
        return len(self._credentials) == 0

    def get_next(self) -> Optional[EmailCredential]:
        """
        Get next email credential using round-robin selection.

        Thread-safe implementation.

        Returns:
            EmailCredential or None if pool is empty
        """
        if not self._credentials:
            return None

        with self._index_lock:
            credential = self._credentials[self._current_index]
            self._current_index = (self._current_index + 1) % len(self._credentials)

        self.log.debug(
            "Selected email from pool",
            email=credential.email,
            pool_size=len(self._credentials),
        )

        return credential

    def get_by_email(self, email: str) -> Optional[EmailCredential]:
        """
        Get credential by email address.

        Args:
            email: Email address to look up

        Returns:
            EmailCredential or None if not found
        """
        for credential in self._credentials:
            if credential.email == email:
                return credential
        return None

    def get_all_emails(self) -> List[str]:
        """Return list of all email addresses in pool."""
        return [cred.email for cred in self._credentials]

    def reload(self) -> None:
        """Reload credentials from environment."""
        with self._index_lock:
            self._credentials = []
            self._current_index = 0
            self._load_credentials()


# Global singleton instance
_email_pool: Optional[EmailPool] = None


def get_email_pool() -> EmailPool:
    """Get the global email pool instance."""
    global _email_pool
    if _email_pool is None:
        _email_pool = EmailPool()
    return _email_pool
