"""Login service for MSEDCL portal authentication"""

from typing import Optional
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

import structlog
from src.automation.browser import BrowserManager
from src.automation.session_manager import SessionManager
from src.automation.captcha import CaptchaSolver
from src.automation.otp import OTPFetcher
from src.automation.templates.msedcl import MSEDCLTemplate
from src.core.config import settings
from src.core.logging import get_logger
from src.models.consumer import Consumer
from src.utils.exceptions import (
    LoginException,
    ConsumerNotFoundError,
    BrowserAutomationException,
    ValidationError,
    OTPError,
)

logger = get_logger(__name__)


class LoginService:
    """Service for handling MSEDCL portal login"""

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
        captcha_solver: CaptchaSolver,
        otp_fetcher: OTPFetcher,
    ):
        """Initialize login service

        Args:
            db: Database session
            browser_manager: Browser manager instance
            session_manager: Session manager instance
            captcha_solver: CAPTCHA solver instance
            otp_fetcher: OTP fetcher instance
        """
        self.db = db
        self.browser_manager = browser_manager
        self.session_manager = session_manager
        self.captcha_solver = captcha_solver
        self.otp_fetcher = otp_fetcher
        self.log = structlog.get_logger(__name__)

    async def check_account_lock(self, consumer_id: UUID) -> bool:
        """Check if consumer account is locked or suspended.

        Args:
            consumer_id: Consumer UUID

        Returns:
            True if account is locked/suspended
        """
        try:
            stmt = select(Consumer).where(Consumer.id == consumer_id)
            result = await self.db.execute(stmt)
            consumer = result.scalar_one_or_none()

            if not consumer:
                return False

            # Check if account status indicates it's suspended or failed
            from src.models.enums import ConsumerStatus

            if consumer.status in [ConsumerStatus.SUSPENDED, ConsumerStatus.FAILED]:
                self.log.warning(
                    "Account is suspended or failed",
                    consumer_id=str(consumer_id),
                    status=consumer.status,
                )
                return True

            return False

        except Exception as e:
            self.log.error(
                "Error checking account lock",
                consumer_id=str(consumer_id),
                error=str(e),
            )
            return False

    async def increment_failed_attempts(self, consumer_id: UUID) -> None:
        """Record failed login attempt by updating failure_reason.

        Args:
            consumer_id: Consumer UUID
        """
        try:
            stmt = select(Consumer).where(Consumer.id == consumer_id)
            result = await self.db.execute(stmt)
            consumer = result.scalar_one_or_none()

            if consumer:
                consumer.failure_reason = "Login failed"
                await self.db.commit()
                self.log.info(
                    "Recorded failed login attempt",
                    consumer_id=str(consumer_id),
                )

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Error recording failed attempt",
                consumer_id=str(consumer_id),
                error=str(e),
            )

    async def reset_failed_attempts(self, consumer_id: UUID) -> None:
        """Clear failed attempt record on successful login.

        Args:
            consumer_id: Consumer UUID
        """
        try:
            stmt = select(Consumer).where(Consumer.id == consumer_id)
            result = await self.db.execute(stmt)
            consumer = result.scalar_one_or_none()

            if consumer:
                consumer.failure_reason = None
                await self.db.commit()
                self.log.info("Cleared failed attempts", consumer_id=str(consumer_id))

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Error clearing failed attempts",
                consumer_id=str(consumer_id),
                error=str(e),
            )

    async def get_consumer_by_login_name(self, login_name: str) -> Optional[Consumer]:
        """Get consumer by login name.

        Args:
            login_name: Login username

        Returns:
            Consumer model or None if not found
        """
        try:
            stmt = select(Consumer).where(Consumer.login_name == login_name)
            result = await self.db.execute(stmt)
            return result.scalar_one_or_none()

        except Exception as e:
            self.log.error(
                "Error getting consumer by login name",
                login_name=login_name,
                error=str(e),
            )
            return None

    async def login(
        self,
        login_name: str,
        password: str,
    ) -> dict:
        """Execute login workflow for MSEDCL portal.

        Args:
            login_name: Login username/account number
            password: Login password

        Returns:
            Dictionary with success status, session_id, and message

        Raises:
            ConsumerNotFoundError: If consumer not found
            ValidationError: If validation fails
            LoginException: If login fails
        """
        self.log.info("Starting login workflow", login_name=login_name)

        # Get consumer by login name
        consumer_db = await self.get_consumer_by_login_name(login_name)
        if not consumer_db:
            raise ConsumerNotFoundError(
                f"Consumer not found with login name: {login_name}"
            )

        consumer_id = consumer_db.id

        # Check if account is locked
        if await self.check_account_lock(consumer_id):
            raise ValidationError(
                "Account locked due to multiple failed login attempts"
            )

        self.log.info(
            "Consumer found",
            consumer_id=str(consumer_id),
            login_name=login_name,
        )

        # Prepare consumer data for automation
        consumer_data = {
            "login_name": login_name,
            "password": password,
        }

        # Create browser context
        context = None
        page = None
        try:
            async with self.browser_manager.new_context() as context:
                page = await context.new_page()

                template = MSEDCLTemplate(
                    page=page,
                    consumer=consumer_data,
                    session_manager=self.session_manager,
                    captcha_solver=self.captcha_solver,
                    otp_fetcher=self.otp_fetcher,
                    log=self.log,
                )

                # Execute login
                await template.login(consumer=consumer_data)

                # Save session
                await self.session_manager.save_session(consumer_id, context)

                # Reset failed attempts on successful login
                await self.reset_failed_attempts(consumer_id)

                self.log.info("Login successful", consumer_id=str(consumer_id))

                return {
                    "success": True,
                    "session_id": str(consumer_id),
                    "message": "Login successful",
                }

        except (ConsumerNotFoundError, ValidationError, LoginException):
            # Increment failed attempts on known errors
            await self.increment_failed_attempts(consumer_id)
            raise
        except Exception as e:
            self.log.error(
                "Unexpected error in login workflow",
                login_name=login_name,
                error=str(e),
                exc_info=True,
            )
            await self.increment_failed_attempts(consumer_id)
            raise LoginException(f"Login failed: {str(e)}")
        finally:
            # Cleanup is handled by context manager
            if page:
                try:
                    await page.close()
                except Exception:
                    pass
