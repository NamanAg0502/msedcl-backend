"""Login automation for MSEDCL portal.

This module handles the login workflow automation including CAPTCHA solving and OTP verification.
"""

from typing import Optional, Union

from playwright.async_api import Page

from src.automation.browser import PageHelper
from src.automation.captcha import CaptchaExtractor, CaptchaSolver
from src.automation.otp_service import OTPService, OTPType
from src.automation.portal.base_automation import BasePortalAutomation
from src.core.config import settings
from src.utils.exceptions import (
    BrowserAutomationException,
    CAPTCHAException,
    OTPError,
)


class LoginAutomation(BasePortalAutomation):
    """Handles MSEDCL portal login automation.

    This class manages:
    - Navigation to login page
    - Credentials filling
    - CAPTCHA solving
    - OTP generation and verification (using IMAP IDLE)
    - Login submission
    """

    # Login form selectors
    SELECTORS = {
        "login_name_input": "input[name='loginId'], input[id='loginId'], input[name='loginName'], input[id*='loginName'], input[placeholder*='Login']",
        "password_input": "input[name='password'], input[type='password'], input[id*='password'], input[placeholder*='Password']",
        "captcha_img": "canvas#captcha, canvas[id*='captcha'], div#divCaptcha canvas, img#captchaImage, img[alt*='captcha'], img[src*='captcha'], img[src*='Captcha'], img[id*='captcha'], img[id*='Captcha']",
        "captcha_input": "input[id='txtInput'], input[name='captchaInput'], input[id*='captcha'], input[placeholder*='Captcha']",
        "generate_otp_btn": "button#loginButton, button#generateOtpBtn, input[type='submit'][value*='Generate OTP'], button[value*='Generate OTP'], input[value*='Generate OTP']",
        "otp_input": "input[id='txtOTP'], input[name='txtOTP'], input[name='txtEmailOTP'], input[id='txtEmailOTP'], input[name='emailOtp'], input[id='emailOtp'], input[id*='emailOtp'], input[id*='EmailOtp'], input[id*='OTP'], input[id*='otp'], input[placeholder*='OTP'], input[placeholder*='otp'], input[type='text']:not([id='loginId']):not([id='password']):not([id='txtInput'])",
        "login_btn": "button#loginButtonOTP, button#loginBtn, input[type='submit'][value*='Login'], button[value*='Login']",
    }

    def __init__(self, captcha_solver: CaptchaSolver, otp_service: OTPService):
        """Initialize login automation.

        Args:
            captcha_solver: CaptchaSolver instance for CAPTCHA solving
            otp_service: OTPService instance for retrieving OTPs from email
        """
        super().__init__()
        self.captcha_solver = captcha_solver
        self.otp_service = otp_service

    async def navigate_to_portal(self, page: Page) -> None:
        """Navigate to MSEDCL login page."""
        try:
            self.log.info("Navigating to login page", url=settings.MSEDCL_LOGIN_URL)

            page_helper = self._create_page_helper(page)
            await page_helper.goto(settings.MSEDCL_LOGIN_URL, wait_until="networkidle")

            self.log.info("Successfully navigated to login page")

        except Exception as e:
            self.log.error(
                "Failed to navigate to login page", error=str(e), exc_info=True
            )
            raise BrowserAutomationException(
                f"Failed to navigate to login page: {str(e)}"
            )

    async def fill_credentials(
        self, page: Page, login_name: str, password: str
    ) -> None:
        """Fill login credentials (username and password)."""
        try:
            self.log.info("Filling login credentials", login_name=login_name)

            page_helper = self._create_page_helper(page)

            await page_helper.wait_and_fill(
                self.SELECTORS["login_name_input"], login_name, timeout=10000
            )
            self.log.debug("Login name filled")

            await page_helper.wait_and_fill(
                self.SELECTORS["password_input"], password, timeout=10000
            )
            self.log.debug("Password filled")

            self.log.info("Login credentials filled successfully")

        except Exception as e:
            self.log.error(
                "Failed to fill login credentials", error=str(e), exc_info=True
            )
            raise BrowserAutomationException(f"Failed to fill credentials: {str(e)}")

    async def solve_captcha(self, page: Page) -> str:
        """Solve CAPTCHA on login page."""
        try:
            self.log.info("Solving CAPTCHA")

            captcha_image_bytes = await CaptchaExtractor.extract_from_page(
                page, self.SELECTORS["captcha_img"]
            )

            captcha_text, confidence = await self.captcha_solver.solve(
                captcha_image_bytes
            )

            if not captcha_text:
                raise CAPTCHAException("CAPTCHA solving returned empty text")

            self.log.info(
                "CAPTCHA solved successfully", text=captcha_text, confidence=confidence
            )
            return captcha_text

        except CAPTCHAException:
            raise
        except Exception as e:
            self.log.error("Failed to solve CAPTCHA", error=str(e), exc_info=True)
            raise CAPTCHAException(f"Failed to solve CAPTCHA: {str(e)}")

    async def generate_otp(self, page: Page, captcha_solution: str, email: str) -> bool:
        """Fill CAPTCHA solution and click Generate OTP button.

        This method:
        1. Connects to IMAP and marks watermark (before clicking)
        2. Fills CAPTCHA and clicks Generate OTP
        3. Detects if CAPTCHA was invalid by listening for error dialogs

        Args:
            page: Playwright Page instance
            captcha_solution: Solved CAPTCHA text
            email: Email address for OTP (used for IMAP connection)

        Returns:
            True if OTP generated successfully, False if invalid CAPTCHA
        """
        try:
            self.log.info("Generating OTP with CAPTCHA solution")

            page_helper = self._create_page_helper(page)

            # Fill CAPTCHA solution
            await page_helper.wait_and_fill(
                self.SELECTORS["captcha_input"], captcha_solution, timeout=10000
            )
            self.log.debug("CAPTCHA solution filled")

            # Connect to IMAP if not already connected
            if not self.otp_service._connected:
                await self.otp_service.connect(email)

            # Mark watermark BEFORE clicking Generate OTP (instant - no fetch)
            await self.otp_service.mark_watermark()

            # Set up dialog listener to detect invalid CAPTCHA
            dialog_accepted = False
            dialog_message = None

            async def handle_dialog(dialog):
                nonlocal dialog_accepted, dialog_message
                self.log.info(
                    "Dialog detected after Generate OTP",
                    type=dialog.type,
                    message=dialog.message,
                )
                dialog_message = dialog.message
                await dialog.accept()
                dialog_accepted = True
                self.log.debug("Dialog accepted")

            page.on("dialog", handle_dialog)

            # Click Generate OTP button
            await page_helper.wait_and_click(
                self.SELECTORS["generate_otp_btn"], timeout=10000
            )
            self.log.debug("Generate OTP button clicked")

            # Wait briefly for dialog to appear
            await page.wait_for_timeout(1000)

            # Remove listener
            page.remove_listener("dialog", handle_dialog)

            # Check if dialog was detected (indicates invalid CAPTCHA)
            if dialog_accepted:
                self.log.warning(
                    "Invalid CAPTCHA dialog detected", message=dialog_message
                )
                return False

            self.log.info("OTP generation successful")
            return True

        except Exception as e:
            self.log.error("Failed to generate OTP", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to generate OTP: {str(e)}")

    async def fetch_otp(self, email: str) -> str:
        """Fetch OTP from email using IMAP IDLE.

        Uses the pre-connected OTPService with watermark for fast retrieval.

        Args:
            email: Email address where OTP was sent

        Returns:
            OTP string

        Raises:
            OTPError: If OTP retrieval fails
        """
        try:
            self.log.info("Waiting for OTP with IMAP IDLE", email=email)

            otp = await self.otp_service.wait_for_otp(
                otp_type=OTPType.LOGIN,
                timeout_seconds=settings.OTP_TIMEOUT_SECONDS,
            )

            if not otp:
                raise OTPError("OTP not found in email")

            self.log.info("OTP received successfully", otp_length=len(otp))
            return otp

        except OTPError:
            raise
        except Exception as e:
            self.log.error("Failed to fetch OTP", error=str(e), exc_info=True)
            raise OTPError(f"Failed to fetch OTP: {str(e)}")

    async def submit_otp(self, page: Page, otp: str) -> bool:
        """Fill OTP and submit login form.

        Returns:
            True if login successful, False if error dialog appeared
        """
        try:
            self.log.info("Submitting OTP for login")

            page_helper = self._create_page_helper(page)

            dialog_accepted = False
            dialog_message = None

            async def handle_dialog(dialog):
                nonlocal dialog_accepted, dialog_message
                self.log.info(
                    "Dialog detected after Login",
                    type=dialog.type,
                    message=dialog.message,
                )
                dialog_message = dialog.message
                await dialog.accept()
                dialog_accepted = True
                self.log.debug("Dialog accepted")

            # Fill OTP
            await page_helper.wait_and_fill(
                self.SELECTORS["otp_input"], otp, timeout=10000
            )
            self.log.debug("OTP filled")

            page.on("dialog", handle_dialog)

            # Click Login button
            await page_helper.wait_and_click(self.SELECTORS["login_btn"], timeout=10000)
            self.log.debug("Login button clicked")

            # Wait briefly for dialog or navigation
            await page.wait_for_timeout(2000)

            page.remove_listener("dialog", handle_dialog)

            if dialog_accepted:
                self.log.warning("Invalid OTP dialog detected", message=dialog_message)
                return False

            # Try to wait for navigation (confirms success)
            try:
                await self._wait_for_navigation(page, timeout=5000)
                self.log.info("Login navigation successful")
            except Exception as e:
                self.log.debug(
                    "Navigation wait timed out, but OTP may still be valid",
                    error=str(e),
                )

            self.log.info("Login submission successful")
            return True

        except Exception as e:
            self.log.error(
                "Failed to submit OTP for login", error=str(e), exc_info=True
            )
            raise BrowserAutomationException(f"Failed to submit OTP: {str(e)}")
