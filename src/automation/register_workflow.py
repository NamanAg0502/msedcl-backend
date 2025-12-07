"""Login workflow automation functions for MSEDCL portal"""

import time

import structlog
from src.automation.browser import PageHelper
from src.automation.otp import OTPFetcher
from src.core.config import settings
from src.utils.exceptions import (
    BrowserAutomationException,
    OTPError,
)

logger = structlog.get_logger()

# MSEDCL Registration Page Selectors
REGISTRATION_SELECTORS = {
    "consumer_id_input": "input[name='consumerNumber']",
    "mobile_number_input": "input[name='mobileNumber']",
    "email_input": "input[name='email']",
    "generate_otp_btn": "button#btnGenerateOTP",
    "otp_input": "input[id='txtEmailOTP']",
    "login_name_input": "input[name='loginName']",
    "password_input": "input[id='password']",
    "confirm_password_input": "input[id='confirmPassword']",
    "submit_btn": "button#submitButton",
}


async def navigate_to_registration_page(page_helper: PageHelper) -> None:
    """Navigate to MSEDCL registration page.

    Args:
        page_helper: PageHelper instance

    Raises:
        BrowserAutomationException: If navigation fails
    """
    try:
        logger.info(
            "Navigating to MSEDCL registration page",
            url=settings.MSEDCL_REGISTRATION_URL,
        )
        await page_helper.goto(
            settings.MSEDCL_REGISTRATION_URL, wait_until="networkidle"
        )
        logger.info("Successfully navigated to registration page")
    except Exception as e:
        logger.error(
            "Failed to navigate to registration page", error=str(e), exc_info=True
        )
        raise BrowserAutomationException(
            f"Failed to navigate to registration page: {str(e)}"
        )


async def fill_registration_details(page_helper: PageHelper, consumer: dict) -> None:
    """Fill registration details in the form.

    Args:
        page_helper: PageHelper instance
        consumer: Consumer dictionary with username, password, email, email_password, mobile_number

    Raises:
        BrowserAutomationException: If filling credentials fails
    """
    try:
        logger.info("Filling registration details", consumer=consumer)

        # Fill registration details
        await page_helper.wait_and_fill(
            REGISTRATION_SELECTORS["consumer_id_input"],
            consumer["consumer_number"],
            timeout=10000,
        )
        await page_helper.wait_and_fill(
            REGISTRATION_SELECTORS["mobile_number_input"],
            consumer["mobile_number"],
            timeout=10000,
        )
        await page_helper.wait_and_fill(
            REGISTRATION_SELECTORS["email_input"],
            consumer["email"],
            timeout=10000,
        )

        # Set up dialog listener to catch dialogs after clicking Generate OTP
        dialog_accepted = False

        async def handle_dialog(dialog):
            nonlocal dialog_accepted

            dialog_msg = dialog.message
            dialog_type = dialog.type
            logger.info(
                f"🔔 Dialog detected after Generate OTP - Type: {dialog_type}, Message: {dialog_msg}"
            )

            await dialog.accept()
            dialog_accepted = True
            logger.info("✓ Dialog accepted")

        # Add dialog listener
        page_helper.page.on("dialog", handle_dialog)

        # Capture timestamp before generating OTP
        # This ensures OTP emails are not filtered by timestamp
        otp_generation_timestamp = time.time()

        logger.info("Clicking generate OTP button with dialog listener active")
        await page_helper.wait_and_click(
            REGISTRATION_SELECTORS["generate_otp_btn"],
            timeout=10000,
        )

        # Wait a moment for dialog to be handled
        await page_helper.page.wait_for_timeout(1000)

        # Remove dialog listener
        page_helper.page.remove_listener("dialog", handle_dialog)

        if dialog_accepted:
            logger.info("Dialog was detected and handled")

        await page_helper.page.wait_for_timeout(10000)  # Wait 10 seconds

        otp_fetcher = OTPFetcher(settings=settings)

        otp = await fetch_otp_from_email(
            otp_fetcher=otp_fetcher,
            email=consumer["email"],
            otp_generation_timestamp=otp_generation_timestamp,
        )
        await page_helper.wait_and_fill(
            REGISTRATION_SELECTORS["otp_input"],
            otp,
            timeout=10000,
        )
        await page_helper.wait_and_fill(
            REGISTRATION_SELECTORS["login_name_input"],
            consumer["login_name"],
            timeout=10000,
        )
        await page_helper.wait_and_fill(
            REGISTRATION_SELECTORS["password_input"],
            consumer["password"],
            timeout=10000,
        )
        await page_helper.wait_and_fill(
            REGISTRATION_SELECTORS["confirm_password_input"],
            consumer["password"],
            timeout=10000,
        )
        await page_helper.wait_and_click(
            REGISTRATION_SELECTORS["submit_btn"],
            timeout=10000,
        )
        await page_helper.wait_for_navigation(timeout=10000)
        logger.debug("Registration details filled successfully")
    except Exception as e:
        logger.error("Failed to fill registration details", error=str(e), exc_info=True)
        raise BrowserAutomationException(
            f"Failed to fill registration details: {str(e)}"
        )


async def check_for_error_dialog(page_helper: PageHelper) -> bool:
    """Check if error dialog is visible on the page.

    Args:
        page_helper: PageHelper instance

    Returns:
        True if error dialog is detected
    """
    dialog_selectors = [
        ".modal:has-text('Invalid'), .modal:has-text('Incorrect')",
        ".dialog:has-text('Invalid'), .dialog:has-text('Incorrect')",
        "[role='dialog']:has-text('Invalid'), [role='dialog']:has-text('Incorrect')",
        ".alert:has-text('Invalid'), .alert:has-text('Incorrect')",
    ]

    for selector_str in dialog_selectors:
        for selector in selector_str.split(", "):
            try:
                if await page_helper.is_visible(selector.strip(), timeout=500):
                    error_msg = await page_helper.get_element_text(selector.strip())
                    logger.warning(
                        "Error dialog detected",
                        message=error_msg[:100] if error_msg else "Unknown",
                    )
                    return True
            except Exception:
                continue

    return False


async def close_error_dialog(page_helper: PageHelper) -> bool:
    """Close error dialog and refresh CAPTCHA.

    Args:
        page_helper: PageHelper instance

    Returns:
        True if dialog was closed successfully
    """
    logger.info("Closing error dialog")

    # Wait for dialog to appear
    await page_helper.page.wait_for_timeout(1000)

    # Try to find and click OK/Close button
    ok_selectors = [
        "button:has-text('OK'), button:has-text('Ok'), button:has-text('ok')",
        "button:has-text('Close'), button:has-text('close')",
        "input[type='button'][value='OK'], input[type='button'][value='Ok']",
    ]

    for selector_str in ok_selectors:
        for selector in selector_str.split(", "):
            try:
                if await page_helper.is_visible(selector.strip(), timeout=1500):
                    await page_helper.wait_and_click(selector.strip(), timeout=5000)
                    await page_helper.page.wait_for_timeout(2000)
                    logger.info("Error dialog closed")
                    return True
            except Exception:
                continue

    # Try Escape key as fallback
    try:
        await page_helper.page.keyboard.press("Escape")
        await page_helper.page.wait_for_timeout(2000)
        if not await check_for_error_dialog(page_helper):
            logger.info("Error dialog closed with Escape key")
            return True
    except Exception:
        pass

    logger.warning("Could not close error dialog")
    return False


async def fetch_otp_from_email(
    otp_fetcher: OTPFetcher,
    email: str,
    otp_generation_timestamp: float | None = None,
) -> str:
    """Fetch OTP from email.

    Args:
        otp_fetcher: OTPFetcher instance
        email: Email address
        otp_generation_timestamp: Timestamp when OTP was generated (uses current time - 15s if None)

    Returns:
        OTP string

    Raises:
        OTPError: If OTP fetch fails
    """
    # Use provided timestamp or calculate with 15-second buffer for clock skew
    if otp_generation_timestamp is None:
        otp_generation_timestamp = time.time() - 15
    logger.info(
        "OTP generation timestamp",
        timestamp=otp_generation_timestamp,
    )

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
