"""Base automation class for MSEDCL portal automation"""

import tempfile
from abc import ABC, abstractmethod
from decimal import Decimal
from pathlib import Path
from typing import Protocol

import structlog
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from src.automation.browser import PageHelper
from src.automation.session_manager import SessionManager
from src.utils.exceptions import CAPTCHAException, OTPError, BrowserAutomationException

logger = structlog.get_logger()


class CaptchaSolver(Protocol):
    """Protocol for CAPTCHA solving"""

    async def solve(self, image_bytes: bytes) -> tuple[str, float]:
        """Solve CAPTCHA from image bytes, returns (CAPTCHA text, confidence)"""
        ...


class OTPFetcher(Protocol):
    """Protocol for OTP fetching"""

    async def fetch_otp(
        self, email: str, timeout: int = 90, pattern: str | None = None
    ) -> str:
        """Fetch OTP from email, returns OTP code"""
        ...


class BaseAutomation(ABC):
    """
    Abstract base for MSEDCL automation flows.

    Provides common functionality for all templates.
    """

    def __init__(
        self,
        page: Page,
        consumer: dict,
        session_manager: SessionManager,
        log: structlog.BoundLogger,
        otp_fetcher: OTPFetcher | None = None,
        captcha_solver: CaptchaSolver | None = None,
    ):
        self.page = PageHelper(page, log)
        self.session_manager = session_manager
        self.captcha = captcha_solver
        self.otp = otp_fetcher
        self.log = log

    @abstractmethod
    async def login(self) -> None:
        """Execute login flow"""

    @abstractmethod
    async def navigate_to_bills(self) -> None:
        """Navigate to bill history page"""

    @abstractmethod
    async def get_available_bills(self) -> list[dict]:
        """
        Get list of available bills.

        Returns: [{month: date, bill_number: str, amount: Decimal}, ...]
        """

    @abstractmethod
    async def download_bill(self, bill_info: dict) -> bytes:
        """Download single bill PDF, return bytes"""

    async def solve_captcha_with_retry(self, max_attempts: int = 3) -> str | None:
        """
        Solve CAPTCHA with retry logic.

        - Get CAPTCHA image
        - Solve with OCR
        - If confidence low, refresh and retry

        Raises: CAPTCHAException after max_attempts
        """
        attempt = 0

        while attempt < max_attempts:
            try:
                self.log.debug(
                    "Solving CAPTCHA", attempt=attempt + 1, max_attempts=max_attempts
                )

                # TODO: Get CAPTCHA image selector from template
                # For now, this is a placeholder that templates will implement
                # The template should:
                # 1. Get CAPTCHA image element
                # 2. Take screenshot of CAPTCHA
                # 3. Call captcha_solver.solve(image_bytes)
                # 4. Return the solved text

                # Placeholder implementation - templates will override or call helper
                raise NotImplementedError(
                    "Templates must implement CAPTCHA image retrieval"
                )

            except CAPTCHAException as e:
                attempt += 1
                if attempt >= max_attempts:
                    self.log.error(
                        "CAPTCHA solving failed after retries",
                        attempts=attempt,
                        error=str(e),
                    )
                    raise

                self.log.warning(
                    "CAPTCHA solving failed, retrying",
                    attempt=attempt,
                    error=str(e),
                )
                # TODO: Refresh CAPTCHA image (template-specific)

            except Exception as e:
                self.log.error(
                    "Unexpected error solving CAPTCHA",
                    attempt=attempt,
                    error=str(e),
                    exc_info=True,
                )
                raise CAPTCHAException(f"Unexpected error solving CAPTCHA: {str(e)}")

    async def handle_otp(self, max_wait: int = 90) -> str:
        """
        Wait for and retrieve OTP.

        - Trigger OTP send on portal
        - Poll email for OTP

        Raises: OTPError on timeout
        """
        try:
            self.log.debug("Handling OTP", max_wait=max_wait)

            # Get email from consumer
            email = self.consumer.get("email_assigned")
            if not email:
                raise OTPError("No email assigned to consumer")

            # Trigger OTP send (template-specific, will be implemented in templates)
            # For now, this is a placeholder

            # Fetch OTP from email
            otp = await self.otp.fetch_otp(email, timeout=max_wait)

            if not otp:
                raise OTPError(f"OTP not received within {max_wait} seconds")

            self.log.info("OTP retrieved successfully")
            return otp

        except OTPError:
            raise
        except Exception as e:
            self.log.error("Error handling OTP", error=str(e), exc_info=True)
            raise OTPError(f"Failed to handle OTP: {str(e)}")

    async def check_for_errors(self) -> None:
        """
        Check page for error messages.

        Raises appropriate exception based on error type.
        """
        try:
            # TODO: Implement error detection based on MSEDCL portal patterns
            # This will be template-specific
            # Common patterns to check:
            # - Error message containers
            # - Alert boxes
            # - Status messages
            # - Redirect to error pages

            # For now, this is a placeholder
            # Templates will implement specific error detection logic

            self.log.debug("Checking for errors on page")
            # Placeholder - no errors detected
            pass

        except Exception as e:
            self.log.error("Error checking for errors", error=str(e), exc_info=True)
            # Don't raise, just log - let the template handle it

    async def take_debug_screenshot(self, name: str) -> str:
        """Take screenshot and save to temp, return path"""
        try:
            self.log.debug("Taking debug screenshot", name=name)

            screenshot_bytes = await self.page.screenshot(name)

            # Save to temp file
            temp_dir = Path(tempfile.gettempdir())
            screenshot_path = (
                temp_dir
                / f"msedcl_debug_{name}_{self.consumer.get('id', 'unknown')}.png"
            )

            with open(screenshot_path, "wb") as f:
                f.write(screenshot_bytes)

            self.log.debug(
                "Debug screenshot saved",
                name=name,
                path=str(screenshot_path),
            )

            return str(screenshot_path)

        except Exception as e:
            self.log.error(
                "Error taking debug screenshot",
                name=name,
                error=str(e),
                exc_info=True,
            )
            # Return empty string on error, don't fail the flow
            return ""
