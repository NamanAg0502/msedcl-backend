"""Session restoration service for resuming authenticated browser sessions"""

from uuid import UUID
from typing import Optional

import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from playwright.async_api import BrowserContext, Page

from src.automation.browser import BrowserManager, PageHelper
from src.automation.session_manager import SessionManager
from src.automation.templates.msedcl import MSEDCLTemplate
from src.core.logging import get_logger
from src.utils.exceptions import (
    BrowserAutomationException,
    ValidationError,
)

logger = get_logger(__name__)


class SessionRestorationService:
    """Service for restoring and using saved browser sessions.

    This service handles:
    - Loading saved session data from database
    - Creating new browser context with restored session
    - Validating that restored session is still active
    - Providing authenticated page for downstream operations
    """

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
    ):
        """Initialize session restoration service.

        Args:
            db: Database session
            browser_manager: Browser manager instance
            session_manager: Session manager instance
        """
        self.db = db
        self.browser_manager = browser_manager
        self.session_manager = session_manager
        self.log = structlog.get_logger(__name__)

    async def restore_authenticated_context(
        self,
        consumer_id: UUID,
    ) -> Optional[BrowserContext]:
        """Restore authenticated browser context from saved session.

        Workflow:
        1. Check if saved session exists
        2. Validate session age (< 1 hour)
        3. Load session data from database
        4. Create new browser context with restored session
        5. Verify session is still valid (navigate to authenticated page)
        6. Return context for use

        Args:
            consumer_id: Consumer UUID whose session to restore

        Returns:
            BrowserContext if successful, None if session invalid/expired

        Raises:
            BrowserAutomationException: If context creation fails
        """
        self.log.info(
            "Attempting to restore authenticated session",
            consumer_id=str(consumer_id),
        )

        try:
            # Step 1: Check if session exists and is fresh
            is_valid = await self.session_manager.is_session_valid(consumer_id)
            if not is_valid:
                self.log.info(
                    "Saved session not valid (expired or missing)",
                    consumer_id=str(consumer_id),
                )
                return None

            # Step 2: Load session data from database
            session_data = await self.session_manager.get_session(consumer_id)
            if not session_data:
                self.log.warning(
                    "No session data found in database",
                    consumer_id=str(consumer_id),
                )
                return None

            # Step 3: Create new context with restored session
            self.log.debug(
                "Creating new context with restored session",
                consumer_id=str(consumer_id),
            )
            context = await self.browser_manager.browser.new_context(
                storage_state=session_data,
                viewport={"width": 1920, "height": 1080},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            )
            self.browser_manager.context_count += 1

            self.log.debug(
                "Context created with restored session",
                consumer_id=str(consumer_id),
                context_count=self.browser_manager.context_count,
            )

            # Step 4: Create page in context
            page = await context.new_page()

            # Step 5: Verify session is still valid by navigating to authenticated page
            # Try to navigate to a page that requires authentication
            try:
                await page.goto(
                    "https://wss.mahadiscom.in/wss/wssuserhome.do",
                    wait_until="networkidle",
                    timeout=30000,
                )

                # Check if we were redirected to login (session expired)
                current_url = page.url
                if "login" in current_url.lower():
                    self.log.warning(
                        "Session expired (redirected to login)",
                        consumer_id=str(consumer_id),
                        current_url=current_url,
                    )
                    # Delete invalid session
                    await self.session_manager.delete_session(consumer_id)
                    await context.close()
                    return None

                self.log.info(
                    "Session restored and validated successfully",
                    consumer_id=str(consumer_id),
                )
                # Update validated_at timestamp
                await self.session_manager.validate_session_online(page, consumer_id)

                # Close the validation page
                await page.close()

                return context

            except Exception as e:
                self.log.warning(
                    "Session validation failed",
                    consumer_id=str(consumer_id),
                    error=str(e),
                )
                await page.close()
                await context.close()
                await self.session_manager.delete_session(consumer_id)
                return None

        except Exception as e:
            self.log.error(
                "Failed to restore session",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise BrowserAutomationException(f"Session restoration failed: {str(e)}")

    async def get_authenticated_page(
        self,
        consumer_id: UUID,
    ) -> Optional[PageHelper]:
        """Get authenticated page helper from restored session.

        This is a convenience method that restores session and returns
        a PageHelper instance for use with MSEDCLTemplate.

        Args:
            consumer_id: Consumer UUID

        Returns:
            PageHelper if session restored successfully, None otherwise
        """
        try:
            context = await self.restore_authenticated_context(consumer_id)
            if not context:
                return None

            page = await context.new_page()
            page_helper = PageHelper(page, retry_count=3, retry_wait_ms=1000)

            self.log.info(
                "Authenticated page helper created",
                consumer_id=str(consumer_id),
            )
            return page_helper

        except Exception as e:
            self.log.error(
                "Failed to get authenticated page",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            return None

    async def get_authenticated_template(
        self,
        consumer_id: UUID,
        log: Optional[structlog.BoundLogger] = None,
    ) -> Optional[MSEDCLTemplate]:
        """Get authenticated MSEDCLTemplate from restored session.

        This creates a template with an authenticated page, ready for
        bill download operations (no login needed).

        Args:
            consumer_id: Consumer UUID
            log: Optional custom logger

        Returns:
            MSEDCLTemplate if session restored successfully, None otherwise
        """
        try:
            context = await self.restore_authenticated_context(consumer_id)
            if not context:
                return None

            page = await context.new_page()

            template = MSEDCLTemplate(
                page=page,
                consumer={},  # Empty consumer dict (no login needed)
                session_manager=self.session_manager,
                captcha_solver=None,  # Not needed for bill download only
                otp_fetcher=None,  # Not needed for bill download only
                log=log or self.log,
            )

            self.log.info(
                "Authenticated template created",
                consumer_id=str(consumer_id),
            )
            return template

        except Exception as e:
            self.log.error(
                "Failed to get authenticated template",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            return None

    async def invalidate_session(self, consumer_id: UUID) -> None:
        """Invalidate a consumer's session (on logout or credential change).

        Args:
            consumer_id: Consumer UUID
        """
        try:
            await self.session_manager.delete_session(consumer_id)
            self.log.info(
                "Session invalidated",
                consumer_id=str(consumer_id),
            )
        except Exception as e:
            self.log.error(
                "Failed to invalidate session",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
