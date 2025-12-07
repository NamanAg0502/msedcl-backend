"""Login workflow automation functions for MSEDCL portal"""

import time
from typing import Tuple

import structlog
from src.automation.browser import PageHelper
from src.automation.captcha import CaptchaExtractor, CaptchaSolver
from src.automation.otp import OTPFetcher
from src.core.config import settings
from src.utils.exceptions import (
    BrowserAutomationException,
    CAPTCHAException,
    OTPError,
)

logger = structlog.get_logger()

# MSEDCL Login Page Selectors
LOGIN_SELECTORS = {
    "login_name_input": "input[name='loginId'], input[id='loginId'], input[name='loginName'], input[id*='loginName'], input[placeholder*='Login']",
    "password_input": "input[name='password'], input[type='password'], input[id*='password'], input[placeholder*='Password']",
    "captcha_img": "canvas#captcha, canvas[id*='captcha'], div#divCaptcha canvas, img#captchaImage, img[alt*='captcha'], img[src*='captcha'], img[src*='Captcha'], img[id*='captcha'], img[id*='Captcha']",
    "captcha_input": "input[id='txtInput'], input[name='captchaInput'], input[id*='captcha'], input[placeholder*='Captcha']",
    "generate_otp_btn": "button#loginButton, button#generateOtpBtn, input[type='submit'][value*='Generate OTP'], button[value*='Generate OTP'], input[value*='Generate OTP']",
    "otp_input": "input[id='txtOTP'], input[name='txtOTP'], input[name='txtEmailOTP'], input[id='txtEmailOTP'], input[name='emailOtp'], input[id='emailOtp'], input[id*='emailOtp'], input[id*='EmailOtp'], input[id*='OTP'], input[id*='otp'], input[placeholder*='OTP'], input[placeholder*='otp'], input[type='text']:not([id='loginId']):not([id='password']):not([id='txtInput'])",
    "login_btn": "button#loginButtonOTP, button#loginBtn, input[type='submit'][value*='Login'], button[value*='Login']",
}


async def navigate_to_login_page(page_helper: PageHelper) -> None:
    """Navigate to MSEDCL login page.

    Args:
        page_helper: PageHelper instance

    Raises:
        BrowserAutomationException: If navigation fails
    """
    try:
        logger.info("Navigating to MSEDCL login page", url=settings.MSEDCL_LOGIN_URL)
        await page_helper.goto(settings.MSEDCL_LOGIN_URL, wait_until="networkidle")
        logger.info("Successfully navigated to login page")
    except Exception as e:
        logger.error("Failed to navigate to login page", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Failed to navigate to login page: {str(e)}")


async def fill_login_credentials(
    page_helper: PageHelper, login_name: str, password: str
) -> None:
    """Fill login credentials in the form.

    Args:
        page_helper: PageHelper instance
        login_name: Login username/account number
        password: Login password

    Raises:
        BrowserAutomationException: If filling credentials fails
    """
    try:
        logger.info("Filling login credentials", login_name=login_name)

        # Fill login name
        await page_helper.wait_and_fill(
            LOGIN_SELECTORS["login_name_input"], login_name, timeout=10000
        )
        logger.debug("Login name filled")

        # Fill password
        await page_helper.wait_and_fill(
            LOGIN_SELECTORS["password_input"], password, timeout=10000
        )
        logger.debug("Password filled")

        logger.info("Login credentials filled successfully")
    except Exception as e:
        logger.error("Failed to fill login credentials", error=str(e), exc_info=True)
        raise BrowserAutomationException(f"Failed to fill credentials: {str(e)}")


async def solve_captcha_with_retry(
    page_helper: PageHelper,
    captcha_solver: CaptchaSolver,
    max_attempts: int | None = None,
) -> None:
    """Solve CAPTCHA with retry logic.

    Args:
        page_helper: PageHelper instance
        captcha_solver: CaptchaSolver instance
        max_attempts: Maximum retry attempts (defaults to config)

    Returns:
        None

    Raises:
        CAPTCHAException: If CAPTCHA solving fails after all retries
    """
    max_attempts = max_attempts or settings.LOGIN_MAX_CAPTCHA_RETRIES
    attempt = 0

    while attempt < max_attempts:
        try:
            attempt += 1
            # Extract CAPTCHA image
            captcha_image_bytes = await CaptchaExtractor.extract_from_page(
                page_helper.page, LOGIN_SELECTORS["captcha_img"]
            )

            # Solve CAPTCHA
            captcha_text, confidence = await captcha_solver.solve(captcha_image_bytes)

            if not captcha_text:
                logger.warning(
                    "CAPTCHA solving returned empty text",
                    attempt=attempt,
                    confidence=confidence,
                )
                if attempt < max_attempts:
                    continue
                raise CAPTCHAException("CAPTCHA solving returned empty text")

            logger.info(
                "CAPTCHA solved successfully",
                text=captcha_text,
                confidence=confidence,
                attempt=attempt,
            )

            # Fill CAPTCHA field
            await page_helper.wait_and_fill(
                LOGIN_SELECTORS["captcha_input"], captcha_text, timeout=10000
            )

            return

        except CAPTCHAException:
            raise
        except Exception as e:
            logger.error(
                "Error solving CAPTCHA",
                attempt=attempt,
                error=str(e),
                exc_info=True,
            )
            if attempt >= max_attempts:
                raise CAPTCHAException(
                    f"Failed to solve CAPTCHA after {max_attempts} attempts: {str(e)}"
                )
        raise CAPTCHAException(f"Failed to solve CAPTCHA after {max_attempts} attempts")


async def clear_captcha_field(page_helper: PageHelper) -> None:
    """Clear CAPTCHA input field to trigger refresh.

    Args:
        page_helper: PageHelper instance
    """
    try:
        await page_helper.wait_and_fill(
            LOGIN_SELECTORS["captcha_input"], "", timeout=5000
        )
        await page_helper.page.wait_for_timeout(1500)  # Wait for new CAPTCHA to load
        logger.debug("CAPTCHA field cleared")
    except Exception as e:
        logger.warning("Error clearing CAPTCHA field", error=str(e))


async def validate_captcha_and_generate_otp(
    page_helper: PageHelper,
) -> Tuple[bool, bool]:
    """Validate CAPTCHA by generating OTP.

    Args:
        page_helper: PageHelper instance

    Returns:
        Tuple of (is_valid, has_error_dialog)
    """
    # Set up dialog listener to catch dialogs after clicking Generate OTP
    dialog_accepted = False
    dialog_message = None

    async def handle_dialog(dialog):
        nonlocal dialog_accepted, dialog_message

        dialog_msg = dialog.message
        logger.info(f"Dialog detected - Message: {dialog_msg}")

        dialog_message = dialog_msg
        await dialog.accept()
        dialog_accepted = True
        logger.info("✓ Dialog accepted")

    # Add dialog listener
    page_helper.page.on("dialog", handle_dialog)

    # Click Generate OTP button
    await page_helper.wait_and_click(LOGIN_SELECTORS["generate_otp_btn"], timeout=10000)

    # Remove dialog listener
    page_helper.page.remove_listener("dialog", handle_dialog)

    # Check if dialog was detected (indicates invalid CAPTCHA)
    if dialog_accepted:
        logger.warning(f"Dialog detected with message: {dialog_message}")
        return (False, True)

    return True, False


async def fetch_otp_from_email(
    otp_fetcher: OTPFetcher,
    email: str,
    otp_generation_timestamp: float | None = None,
) -> str:
    """Fetch OTP from email after successful validation.

    Args:
        otp_fetcher: OTPFetcher instance
        email: Email address
        otp_generation_timestamp: Timestamp when OTP was generated (uses current time if None)

    Returns:
        OTP string

    Raises:
        OTPError: If OTP fetch fails
    """
    # Use provided timestamp or record current time for email filtering
    # The timestamp should be captured before CAPTCHA solving begins
    if otp_generation_timestamp is None:
        otp_generation_timestamp = time.time() - 15

    try:
        otp = await otp_fetcher.fetch_otp(
            target_email=email,
            timeout_seconds=settings.OTP_TIMEOUT_SECONDS,
            poll_interval=settings.OTP_POLL_INTERVAL,
            after_timestamp=otp_generation_timestamp,
        )

        if not otp:
            raise OTPError("OTP not found in email")

        logger.info("OTP received successfully", otp_length=len(otp))
        return otp

    except OTPError:
        raise
    except Exception as e:
        logger.error("Error fetching OTP", error=str(e), exc_info=True)
        raise OTPError(f"Failed to fetch OTP: {str(e)}")


async def validate_otp_and_submit(page_helper: PageHelper, otp: str) -> Tuple[bool, bool]:
    """Fill OTP, submit, and detect if OTP is invalid via dialog.

    Args:
        page_helper: PageHelper instance
        otp: OTP string

    Returns:
        Tuple of (is_valid, has_error_dialog)
        - is_valid: True if OTP was accepted (no dialog)
        - has_error_dialog: True if invalid OTP dialog was detected

    Raises:
        BrowserAutomationException: If filling OTP or submitting fails
    """
    logger.info("Filling OTP and submitting login")

    # Set up dialog listener to catch dialogs after clicking Login
    dialog_accepted = False
    dialog_message = None

    async def handle_dialog(dialog):
        nonlocal dialog_accepted, dialog_message

        dialog_msg = dialog.message
        logger.info(f"Dialog detected - Message: {dialog_msg}")

        dialog_message = dialog_msg
        await dialog.accept()
        dialog_accepted = True
        logger.info("✓ Dialog accepted")

    try:
        # Fill OTP field
        await page_helper.wait_and_fill(
            LOGIN_SELECTORS["otp_input"], otp, timeout=10000
        )
        logger.debug("OTP filled successfully")

        # Add dialog listener before clicking submit
        page_helper.page.on("dialog", handle_dialog)

        # Click Login button
        await page_helper.wait_and_click(LOGIN_SELECTORS["login_btn"], timeout=10000)
        logger.info("Login button clicked")

        # Remove dialog listener
        page_helper.page.remove_listener("dialog", handle_dialog)

        # Check if dialog was detected (indicates invalid OTP)
        if dialog_accepted:
            logger.warning(f"Invalid OTP dialog detected with message: {dialog_message}")
            return (False, True)

        # Wait for navigation to confirm success
        try:
            await page_helper.wait_for_navigation(timeout=5000)
            logger.info("Login navigation successful")
        except Exception as e:
            logger.debug("Navigation wait timed out, but OTP may still be valid", error=str(e))

        return (True, False)

    except Exception as e:
        logger.error("Failed to fill OTP or submit login", error=str(e), exc_info=True)
        # Remove dialog listener if still attached
        try:
            page_helper.page.remove_listener("dialog", handle_dialog)
        except Exception:
            pass
        raise BrowserAutomationException(
            f"Failed to complete login submission: {str(e)}"
        )


async def fill_otp_and_submit(page_helper: PageHelper, otp: str) -> None:
    """Fill OTP and submit login form (legacy function for backward compatibility).

    Args:
        page_helper: PageHelper instance
        otp: OTP string

    Raises:
        BrowserAutomationException: If filling OTP or submitting fails
    """
    is_valid, _ = await validate_otp_and_submit(page_helper, otp)
    if not is_valid:
        raise OTPError("OTP was rejected by the server")
