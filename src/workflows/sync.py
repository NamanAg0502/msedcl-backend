"""Sync workflow: login → download latest bill"""

from typing import Dict, Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.automation.browser import BrowserManager
from src.automation.session_manager import SessionManager
from src.automation.captcha import CaptchaSolver
from src.automation.otp import OTPFetcher
from src.services.login import LoginService
from src.services.bill_download import BillDownloadService
from src.storage.supabase_client import SupabaseStorageClient
from src.workflows.base import BaseWorkflow
from src.workflows.steps.bill_download import IncrementalBillDownloadStep
from src.utils.exceptions import (
    LoginException,
    ConsumerNotFoundError,
    BrowserAutomationException,
)


class SyncWorkflow(BaseWorkflow):
    """
    Incremental sync workflow for existing consumers.

    Steps:
    1. Login to MSEDCL portal
    2. Download latest bill (if available)
    3. Update consumer last_sync_at
    """

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
        captcha_solver: CaptchaSolver,
        otp_fetcher: OTPFetcher,
        storage_client: SupabaseStorageClient,
    ):
        """Initialize sync workflow.

        Args:
            db: Database session
            browser_manager: Browser manager instance
            session_manager: Session manager instance
            captcha_solver: CAPTCHA solver instance
            otp_fetcher: OTP fetcher instance
            storage_client: Supabase storage client
        """
        super().__init__()
        self.db = db
        self.browser_manager = browser_manager
        self.session_manager = session_manager
        self.captcha_solver = captcha_solver
        self.otp_fetcher = otp_fetcher
        self.storage_client = storage_client

        # Initialize services
        self.login_service = LoginService(
            db=db,
            browser_manager=browser_manager,
            session_manager=session_manager,
            captcha_solver=captcha_solver,
            otp_fetcher=otp_fetcher,
        )

        self.bill_service = BillDownloadService(
            db=db,
            storage_client=storage_client,
        )

    async def execute(
        self,
        login_name: str,
        password: str,
    ) -> Dict:
        """Execute sync workflow.

        Args:
            login_name: Login username
            password: Login password

        Returns:
            Dictionary with keys:
                - success: bool
                - session_id: UUID
                - message: str
                - bill_downloaded: bool
                - bill_id: Optional[UUID]

        Raises:
            ConsumerNotFoundError: If consumer not found
            LoginException: If login fails
            BrowserAutomationException: If bill download fails
        """
        self._log_workflow_start(
            "Sync",
            login_name=login_name,
        )

        session_id = None
        bill_downloaded = False
        bill_id = None

        try:
            # Step 1: Login
            # This handles login workflow and saves session
            login_result = await self.login_service.login(
                login_name=login_name,
                password=password,
            )

            session_id = UUID(login_result["session_id"])

            self.log.info(
                "Login completed",
                session_id=str(session_id),
            )

            # Step 2: Download latest bill
            # Similar to registration, we need the logged-in page context
            # For now, we'll implement this as a separate API call
            # that can be invoked after login

            self.log.warning(
                "Bill download in sync workflow not yet implemented",
                session_id=str(session_id),
            )

            self._log_workflow_complete(
                "Sync",
                session_id=str(session_id),
                bill_downloaded=bill_downloaded,
            )

            return {
                "success": True,
                "session_id": str(session_id),
                "message": "Sync successful. Use /bills/download endpoint to download bills.",
                "bill_downloaded": bill_downloaded,
                "bill_id": str(bill_id) if bill_id else None,
            }

        except (ConsumerNotFoundError, LoginException) as e:
            self._log_workflow_error("Sync", e, login_name=login_name)
            raise

        except Exception as e:
            self._log_workflow_error(
                "Sync",
                e,
                login_name=login_name,
                session_id=str(session_id) if session_id else None,
            )
            raise LoginException(f"Sync workflow failed: {str(e)}")
