"""Register service for MSEDCL portal registration"""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, insert, text

import structlog
from src.automation.browser import BrowserManager
from src.automation.session_manager import SessionManager
from src.automation.otp import OTPFetcher
from src.automation.templates.msedcl import MSEDCLTemplate
from src.core.config import settings
from src.core.logging import get_logger
from src.models.tables import consumers
from src.models.enums import ConsumerStatus
from src.utils.exceptions import (
    LoginException,
    DuplicateConsumerError,
    ValidationError,
)
from src.utils.login_name import (
    generate_unique_login_name,
    generate_default_password,
    generate_mobile_number,
)

logger = get_logger(__name__)


class RegisterService:
    """Service for handling MSEDCL portal registration"""

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
        otp_fetcher: OTPFetcher,
    ):
        """Initialize register service

        Args:
            db: Database session
            browser_manager: Browser manager instance
            session_manager: Session manager instance
            otp_fetcher: OTP fetcher instance
        """
        self.db = db
        self.browser_manager = browser_manager
        self.session_manager = session_manager
        self.otp_fetcher = otp_fetcher
        self.log = structlog.get_logger(__name__)

    async def get_consumer_by_login_name(self, login_name: str) -> dict | None:
        """Get consumer by login name (username).

        Args:
            login_name: Login username

        Returns:
            Consumer row or None if not found
        """
        try:
            stmt = select(consumers).where(consumers.c.login_name == login_name)
            result = await self.db.execute(stmt)
            row = result.fetchone()
            return dict(row) if row else None

        except Exception as e:
            self.log.error(
                "Error getting consumer by login name",
                login_name=login_name,
                error=str(e),
            )
            return None

    async def register(
        self,
        consumer_number: str,
    ) -> dict:
        """Execute registration workflow for MSEDCL portal.

        Args:
            consumer_number: MSEDCL consumer number

        Returns:
            Dictionary with success status, consumer_id, and message

        Raises:
            DuplicateConsumerError: If consumer already exists
            ValidationError: If validation fails
            LoginException: If registration fails
        """
        self.log.info("Starting registration workflow", consumer_number=consumer_number)

        # Generate unique login name
        login_name = await generate_unique_login_name(self.db, consumer_number)
        self.log.info(
            "Generated login name",
            login_name=login_name,
            consumer_number=consumer_number,
        )

        # Generate default password (same for all)
        password = generate_default_password()
        mobile_number = generate_mobile_number()

        # Use GMAIL_ACCOUNT from settings
        email = settings.GMAIL_ACCOUNT

        # Email password from environment for OTP
        email_password = settings.GMAIL_APP_PASSWORD
        if not email or not email_password:
            raise ValueError(
                "GMAIL_ACCOUNT or GMAIL_APP_PASSWORD not found in environment"
            )

        # Create browser context
        context = None
        page = None
        consumer_id = None
        try:
            async with self.browser_manager.new_context() as context:
                page = await context.new_page()

                consumer = {
                    "consumer_number": consumer_number,
                    "mobile_number": mobile_number,
                    "email": email,
                    "email_password": email_password,
                    "login_name": login_name,
                    "password": password,
                }

                template = MSEDCLTemplate(
                    page=page,
                    consumer=consumer,
                    session_manager=self.session_manager,
                    otp_fetcher=self.otp_fetcher,
                    log=self.log,
                )

                # Create consumer record in database FIRST
                self.log.info(
                    "Creating consumer record",
                    email=email,
                    login_name=login_name,
                )

                insert_stmt = (
                    insert(consumers)
                    .values(
                        msedcl_consumer_id=consumer_number,
                        login_name=login_name,
                        password_encrypted=password,
                        email_assigned=email,
                        mobile_number=mobile_number,
                        status=text(
                            f"'{ConsumerStatus.PENDING.value}'::consumer_status_enum"
                        ),
                    )
                    .returning(consumers.c.id)
                )
                result = await self.db.execute(insert_stmt)
                await self.db.commit()

                # Get the generated consumer_id from the RETURNING clause
                consumer_id = result.scalar_one()

                self.log.info(
                    "Consumer created in database",
                    consumer_id=str(consumer_id),
                    email=email,
                )

                # Execute registration workflow
                await template.register(consumer=consumer)

                # Save session AFTER consumer is committed
                await self.session_manager.save_session(consumer_id, context)

                self.log.info("Registration successful", consumer_id=str(consumer_id))

                return {
                    "success": True,
                    "consumer_id": str(consumer_id),
                    "message": "Registration successful",
                }

        except (DuplicateConsumerError, ValidationError):
            await self.db.rollback()
            raise
        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Unexpected error in registration workflow",
                error=str(e),
                exc_info=True,
            )
            raise LoginException(f"Registration failed: {str(e)}")
        finally:
            # Cleanup is handled by context manager
            if page:
                try:
                    await page.close()
                except Exception:
                    pass
