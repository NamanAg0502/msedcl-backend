"""Registration workflow: register → login → download all bills"""

from typing import Dict
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.automation.browser import BrowserManager
from src.automation.session_manager import SessionManager
from src.automation.otp import OTPFetcher
from src.services.register import RegisterService
from src.services.bill_download import BillDownloadService
from src.storage.supabase_client import SupabaseStorageClient
from src.workflows.base import BaseWorkflow
from src.workflows.steps.bill_download import BulkBillDownloadStep
from src.utils.exceptions import (
    LoginException,
    DuplicateConsumerError,
    BrowserAutomationException,
)


class RegistrationWorkflow(BaseWorkflow):
    """
    Complete registration workflow for new consumers.

    Steps:
    1. Register on MSEDCL portal (handled by RegisterService)
    2. Login to portal (handled by RegisterService)
    3. Download all available bills
    4. Update consumer status to ACTIVE
    """

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
        otp_fetcher: OTPFetcher,
        storage_client: SupabaseStorageClient,
    ):
        """Initialize registration workflow.

        Args:
            db: Database session
            browser_manager: Browser manager instance
            session_manager: Session manager instance
            otp_fetcher: OTP fetcher instance
            storage_client: Supabase storage client
        """
        super().__init__()
        self.db = db
        self.browser_manager = browser_manager
        self.session_manager = session_manager
        self.otp_fetcher = otp_fetcher
        self.storage_client = storage_client

        # Initialize services
        self.register_service = RegisterService(
            db=db,
            browser_manager=browser_manager,
            session_manager=session_manager,
            otp_fetcher=otp_fetcher,
        )

        self.bill_service = BillDownloadService(
            db=db,
            storage_client=storage_client,
        )

    async def execute(
        self,
        consumer_number: str,
    ) -> Dict:
        """Execute complete registration workflow.

        Args:
            consumer_number: MSEDCL consumer number

        Returns:
            Dictionary with keys:
                - success: bool
                - consumer_id: UUID
                - message: str
                - bills_downloaded: int
                - bills_failed: int

        Raises:
            DuplicateConsumerError: If consumer already exists
            LoginException: If registration/login fails
            BrowserAutomationException: If bill download fails
        """
        self._log_workflow_start(
            "Registration",
            consumer_number=consumer_number,
        )

        consumer_id = None
        success_count = 0
        failed_count = 0

        try:
            # Step 1 & 2: Register and Login (handled by RegisterService)
            # This creates consumer record, registers on portal, logs in, and saves session
            result = await self.register_service.register(consumer_number=consumer_number)

            consumer_id = UUID(result["consumer_id"])

            self.log.info(
                "Registration and login completed",
                consumer_id=str(consumer_id),
            )

            # Step 3: Download all bills
            # Note: The page is already logged in and session is saved
            # We need to create a new browser context with the saved session
            # For simplicity, we'll skip bill download in registration for now
            # and rely on first sync to download bills

            # TODO: Implement bill download in registration workflow
            # This would require:
            # 1. Loading the saved session
            # 2. Creating a new page with that session
            # 3. Running BulkBillDownloadStep

            self.log.warning(
                "Bill download in registration workflow not yet implemented",
                consumer_id=str(consumer_id),
            )

            self._log_workflow_complete(
                "Registration",
                consumer_id=str(consumer_id),
                bills_downloaded=success_count,
                bills_failed=failed_count,
            )

            return {
                "success": True,
                "consumer_id": str(consumer_id),
                "message": "Registration successful. Bills will be downloaded on first sync.",
                "bills_downloaded": success_count,
                "bills_failed": failed_count,
            }

        except (DuplicateConsumerError, LoginException) as e:
            self._log_workflow_error("Registration", e, consumer_number=consumer_number)
            raise

        except Exception as e:
            self._log_workflow_error(
                "Registration",
                e,
                consumer_number=consumer_number,
                consumer_id=str(consumer_id) if consumer_id else None,
            )
            raise LoginException(f"Registration workflow failed: {str(e)}")
