"""Browser automation using Playwright with lifecycle management"""

import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import AsyncGenerator

import structlog
from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)
from playwright.async_api import (
    TimeoutError as PlaywrightTimeoutError,
)

from src.core.config import Settings
from src.utils.exceptions import BrowserAutomationException

logger = structlog.get_logger()


class BrowserManager:
    """
    Manages Playwright browser lifecycle.

    - Single browser instance, multiple contexts
    - Automatic restart on memory threshold or error count
    - Context-per-job isolation
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.playwright: Playwright | None = None
        self.browser: Browser | None = None
        self.context_count = 0
        self.error_count = 0
        self.started_at: datetime | None = None
        self.log = structlog.get_logger(__name__)

    async def start(self) -> None:
        """
        Start Playwright and launch browser.

        Browser args:
        - --disable-dev-shm-usage
        - --no-sandbox (if in Docker)
        - --disable-gpu

        Headless: based on settings.PLAYWRIGHT_HEADLESS (default True)
        """
        try:
            self.log.info("Starting Playwright browser")
            self.playwright = await async_playwright().start()

            # Build browser arguments
            browser_args = [
                "--disable-dev-shm-usage",
                "--disable-gpu",
            ]

            # Add --no-sandbox if running in Docker
            if self._is_docker():
                browser_args.append("--no-sandbox")
                self.log.debug("Running in Docker, adding --no-sandbox flag")

            # Launch browser
            self.browser = await self.playwright.chromium.launch(
                headless=self.settings.PLAYWRIGHT_HEADLESS,
                args=browser_args,
            )

            self.started_at = datetime.utcnow()
            self.context_count = 0
            self.error_count = 0

            self.log.info(
                "Browser started successfully",
                headless=self.settings.PLAYWRIGHT_HEADLESS,
                args=browser_args,
            )
        except Exception as e:
            self.log.error("Failed to start browser", error=str(e), exc_info=True)
            raise BrowserAutomationException(f"Failed to start browser: {str(e)}")

    async def stop(self) -> None:
        """Close browser and Playwright"""
        try:
            if self.browser:
                await self.browser.close()
                self.browser = None
                self.log.debug("Browser closed")

            if self.playwright:
                await self.playwright.stop()
                self.playwright = None
                self.log.debug("Playwright stopped")

            self.started_at = None
            self.log.info("Browser manager stopped successfully")
        except Exception as e:
            self.log.error("Error stopping browser", error=str(e), exc_info=True)
            # Don't raise, try to clean up as much as possible
            self.browser = None
            self.playwright = None

    async def restart_if_needed(self) -> None:
        """
        Restart browser if:
        - Running > 1 hour
        - Error count > 10
        - Context count > 100
        """
        should_restart = False
        reason = None

        if not self.browser or not self.started_at:
            return

        # Check runtime
        runtime = datetime.utcnow() - self.started_at
        if runtime > timedelta(hours=1):
            should_restart = True
            reason = f"Runtime exceeded 1 hour: {runtime}"

        # Check error count
        if self.error_count > 10:
            should_restart = True
            reason = f"Error count exceeded threshold: {self.error_count}"

        # Check context count
        if self.context_count > 100:
            should_restart = True
            reason = f"Context count exceeded threshold: {self.context_count}"

        if should_restart:
            self.log.warning("Restarting browser", reason=reason)
            await self.stop()
            await self.start()

    @asynccontextmanager
    async def new_context(
        self,
        session_data: dict | None = None,
    ) -> AsyncGenerator[BrowserContext, None]:
        """
        Create new browser context.

        - If session_data provided, restore storage state
        - Yield context
        - Close context on exit
        - Increment context_count
        """
        if not self.browser:
            raise BrowserAutomationException("Browser not started. Call start() first.")

        context = None
        try:
            # Check if restart is needed before creating context
            await self.restart_if_needed()

            # Create context with optional storage state
            context_options = {
                "viewport": {"width": 1920, "height": 1080},
                "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            }

            if session_data:
                context_options["storage_state"] = session_data
                self.log.debug("Creating context with restored session data")

            context = await self.browser.new_context(**context_options)
            self.context_count += 1

            self.log.debug(
                "Browser context created",
                context_count=self.context_count,
                has_session=session_data is not None,
            )

            yield context

        except Exception as e:
            self.error_count += 1
            self.log.error(
                "Error in browser context",
                error=str(e),
                error_count=self.error_count,
                exc_info=True,
            )
            raise
        finally:
            if context:
                try:
                    await context.close()
                    self.log.debug("Browser context closed")
                except Exception as e:
                    self.log.warning("Error closing context", error=str(e))

    async def health_check(self) -> bool:
        """Check if browser is responsive"""
        try:
            if not self.browser:
                return False

            # Try to get browser version as a simple health check
            version = self.browser.version
            if version:
                return True
            return False
        except Exception as e:
            self.log.warning("Browser health check failed", error=str(e))
            return False

    def _is_docker(self) -> bool:
        """Check if running in Docker container"""
        # Check for common Docker indicators
        if os.path.exists("/.dockerenv"):
            return True

        # Check cgroup file
        cgroup_path = "/proc/self/cgroup"
        if os.path.exists(cgroup_path):
            try:
                with open(cgroup_path, "r") as f:
                    content = f.read()
                    if "docker" in content:
                        return True
            except Exception:
                # If we can't read the file, assume not Docker
                pass

        return False


class PageHelper:
    """
    Utility class for common page operations.

    Wraps Playwright page with retry logic and logging.
    """

    def __init__(self, page: Page, log: structlog.BoundLogger):
        self.page = page
        self.log = log

    async def goto(self, url: str, wait_until: str = "networkidle") -> None:
        """Navigate with retry on timeout"""
        max_retries = 3
        retry_count = 0

        while retry_count < max_retries:
            try:
                self.log.debug("Navigating to URL", url=url, attempt=retry_count + 1)
                await self.page.goto(url, wait_until=wait_until, timeout=30000)
                self.log.debug("Navigation successful", url=url)
                return
            except PlaywrightTimeoutError as e:
                retry_count += 1
                if retry_count >= max_retries:
                    self.log.error(
                        "Navigation timeout after retries",
                        url=url,
                        attempts=retry_count,
                    )
                    raise BrowserAutomationException(
                        f"Navigation timeout to {url} after {retry_count} attempts"
                    )
                self.log.warning(
                    "Navigation timeout, retrying", url=url, attempt=retry_count
                )
            except Exception as e:
                self.log.error("Navigation error", url=url, error=str(e), exc_info=True)
                raise BrowserAutomationException(
                    f"Navigation failed to {url}: {str(e)}"
                )

    async def wait_and_click(self, selector: str, timeout: int = 10000) -> None:
        """Wait for element and click"""
        try:
            self.log.debug("Waiting for element to click", selector=selector)
            await self.page.wait_for_selector(
                selector, state="visible", timeout=timeout
            )
            await self.page.click(selector, timeout=timeout)
            self.log.debug("Element clicked", selector=selector)
        except PlaywrightTimeoutError:
            self.log.error("Timeout waiting for element to click", selector=selector)
            raise BrowserAutomationException(f"Timeout waiting for element: {selector}")
        except Exception as e:
            self.log.error("Error clicking element", selector=selector, error=str(e))
            raise BrowserAutomationException(f"Failed to click {selector}: {str(e)}")

    async def wait_and_fill(
        self, selector: str, value: str, timeout: int = 10000
    ) -> None:
        """Wait for element and fill with proper event triggering"""
        try:
            self.log.debug(
                "Waiting for element to fill",
                selector=selector,
                value_length=len(str(value)) if value else 0,
            )
            await self.page.wait_for_selector(
                selector, state="visible", timeout=timeout
            )

            # Clear the field first using triple-click (select all) + delete
            # This works cross-platform unlike Control+A/Meta+A
            await self.page.click(selector, click_count=3, timeout=timeout)
            await self.page.keyboard.press("Backspace")
            await self.page.wait_for_timeout(100)  # Small delay for clearing

            # Also try to clear using fill with empty string first
            try:
                await self.page.fill(selector, "", timeout=1000)
            except Exception:
                pass  # Ignore if fill doesn't work

            # Fill with the value using type for better compatibility
            if value:
                await self.page.type(selector, str(value), delay=50, timeout=timeout)

            # Trigger input and change events to ensure form validation
            await self.page.evaluate(
                """(selector) => {
                    const element = document.querySelector(selector);
                    if (element) {
                        element.dispatchEvent(new Event('input', { bubbles: true }));
                        element.dispatchEvent(new Event('change', { bubbles: true }));
                        element.dispatchEvent(new Event('blur', { bubbles: true }));
                        // Also trigger keyup for some forms
                        element.dispatchEvent(new Event('keyup', { bubbles: true }));
                    }
                }""",
                selector,
            )

            # Verify the value was filled
            filled_value = await self.page.input_value(selector)
            self.log.debug(
                "Element filled",
                selector=selector,
                filled_value_length=len(str(filled_value)) if filled_value else 0,
            )

            if str(filled_value) != str(value):
                self.log.warning(
                    "Value mismatch after fill",
                    selector=selector,
                    expected=value,
                    actual=filled_value,
                )
        except PlaywrightTimeoutError:
            self.log.error("Timeout waiting for element to fill", selector=selector)
            raise BrowserAutomationException(f"Timeout waiting for element: {selector}")
        except Exception as e:
            self.log.error("Error filling element", selector=selector, error=str(e))
            raise BrowserAutomationException(f"Failed to fill {selector}: {str(e)}")

    async def wait_for_navigation(self, timeout: int = 30000) -> None:
        """Wait for navigation to complete"""
        try:
            self.log.debug("Waiting for navigation")
            await self.page.wait_for_load_state("networkidle", timeout=timeout)
            self.log.debug("Navigation completed")
        except PlaywrightTimeoutError:
            self.log.warning("Navigation timeout, continuing anyway")
            # Don't raise, sometimes pages don't fully load
        except Exception as e:
            self.log.warning("Error waiting for navigation", error=str(e))

    async def get_element_text(self, selector: str) -> str | None:
        """Get text content of element, None if not found

        For input fields, retrieves the value attribute instead of text content.
        """
        try:
            element = await self.page.query_selector(selector)
            if element:
                # For input fields, get value attribute instead of text_content
                tag_name = await element.evaluate("el => el.tagName.toLowerCase()")
                if tag_name == "input" or tag_name == "textarea":
                    value = await element.input_value()
                    return value.strip() if value else None
                else:
                    text = await element.text_content()
                    return text.strip() if text else None
            return None
        except Exception as e:
            self.log.debug(
                "Error getting element text", selector=selector, error=str(e)
            )
            return None

    async def screenshot(self, name: str) -> bytes:
        """Take screenshot, return bytes"""
        try:
            self.log.debug("Taking screenshot", name=name)
            screenshot_bytes = await self.page.screenshot(full_page=True)
            self.log.debug(
                "Screenshot taken", name=name, size_bytes=len(screenshot_bytes)
            )
            return screenshot_bytes
        except Exception as e:
            self.log.error("Error taking screenshot", name=name, error=str(e))
            raise BrowserAutomationException(f"Failed to take screenshot: {str(e)}")

    async def is_visible(self, selector: str, timeout: int = 5000) -> bool:
        """Check if element is visible"""
        try:
            await self.page.wait_for_selector(
                selector, state="visible", timeout=timeout
            )
            return True
        except PlaywrightTimeoutError:
            return False
        except Exception as e:
            self.log.debug("Error checking visibility", selector=selector, error=str(e))
            return False

    async def select_option(self, selector: str, value: str) -> None:
        """Select dropdown option"""
        try:
            self.log.debug("Selecting option", selector=selector, value=value)
            await self.page.wait_for_selector(selector, state="visible", timeout=10000)
            await self.page.select_option(selector, value, timeout=10000)
            self.log.debug("Option selected", selector=selector, value=value)
        except PlaywrightTimeoutError:
            self.log.error("Timeout selecting option", selector=selector)
            raise BrowserAutomationException(f"Timeout selecting option in {selector}")
        except Exception as e:
            self.log.error("Error selecting option", selector=selector, error=str(e))
            raise BrowserAutomationException(
                f"Failed to select option in {selector}: {str(e)}"
            )
