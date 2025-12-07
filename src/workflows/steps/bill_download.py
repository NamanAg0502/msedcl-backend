"""Bill download workflow steps"""

from typing import Tuple, List, Optional
from uuid import UUID

import structlog
from playwright.async_api import Page

from src.automation.browser import PageHelper
from src.automation.templates.msedcl import MSEDCLTemplate
from src.automation.session_manager import SessionManager
from src.services.bill_download import BillDownloadService
from src.storage.supabase_client import SupabaseStorageClient
from src.utils.exceptions import BrowserAutomationException

logger = structlog.get_logger()


class BulkBillDownloadStep:
    """
    Workflow step for downloading all available bills.

    Used in initial registration workflow.
    """

    def __init__(
        self,
        bill_service: BillDownloadService,
        session_manager: SessionManager,
        storage_client: SupabaseStorageClient,
    ):
        """Initialize bulk bill download step.

        Args:
            bill_service: Bill download service
            session_manager: Session manager for browser context
            storage_client: Supabase storage client
        """
        self.bill_service = bill_service
        self.session_manager = session_manager
        self.storage_client = storage_client
        self.log = structlog.get_logger(__name__)

    async def execute(
        self,
        consumer_id: UUID,
        page: Page,
    ) -> Tuple[int, int, List[UUID]]:
        """Execute bulk bill download step.

        Args:
            consumer_id: Consumer UUID
            page: Playwright page instance (already logged in)

        Returns:
            Tuple of (success_count, failed_count, list_of_bill_ids)

        Raises:
            BrowserAutomationException: If download fails
        """
        self.log.info("Executing bulk bill download step", consumer_id=str(consumer_id))

        try:
            # Create page helper
            page_helper = PageHelper(page, self.log)

            # Create template instance
            # Note: For bill download, we don't need captcha_solver or otp_fetcher
            template = MSEDCLTemplate(
                page=page,
                consumer={},  # Empty consumer dict, not needed for bill download
                session_manager=self.session_manager,
                log=self.log,
                captcha_solver=None,
                otp_fetcher=None,
            )

            # Download all bills
            success_count, failed_count, bill_ids = await self.bill_service.download_all_bills(
                consumer_id=consumer_id,
                template=template,
            )

            self.log.info(
                "Bulk bill download step completed",
                consumer_id=str(consumer_id),
                success_count=success_count,
                failed_count=failed_count,
            )

            return (success_count, failed_count, bill_ids)

        except Exception as e:
            self.log.error(
                "Bulk bill download step failed",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise BrowserAutomationException(f"Bulk bill download failed: {str(e)}")


class IncrementalBillDownloadStep:
    """
    Workflow step for downloading only the latest bill.

    Used in sync workflow.
    """

    def __init__(
        self,
        bill_service: BillDownloadService,
        session_manager: SessionManager,
        storage_client: SupabaseStorageClient,
    ):
        """Initialize incremental bill download step.

        Args:
            bill_service: Bill download service
            session_manager: Session manager for browser context
            storage_client: Supabase storage client
        """
        self.bill_service = bill_service
        self.session_manager = session_manager
        self.storage_client = storage_client
        self.log = structlog.get_logger(__name__)

    async def execute(
        self,
        consumer_id: UUID,
        page: Page,
    ) -> Tuple[bool, Optional[UUID]]:
        """Execute incremental bill download step.

        Args:
            consumer_id: Consumer UUID
            page: Playwright page instance (already logged in)

        Returns:
            Tuple of (downloaded, bill_id_or_none)

        Raises:
            BrowserAutomationException: If download fails
        """
        self.log.info("Executing incremental bill download step", consumer_id=str(consumer_id))

        try:
            # Create page helper
            page_helper = PageHelper(page, self.log)

            # Create template instance
            template = MSEDCLTemplate(
                page=page,
                consumer={},
                session_manager=self.session_manager,
                log=self.log,
                captcha_solver=None,
                otp_fetcher=None,
            )

            # Download latest bill
            downloaded, bill_id = await self.bill_service.download_latest_bill(
                consumer_id=consumer_id,
                template=template,
            )

            if downloaded:
                self.log.info(
                    "Incremental bill download step completed - new bill downloaded",
                    consumer_id=str(consumer_id),
                    bill_id=str(bill_id),
                )
            else:
                self.log.info(
                    "Incremental bill download step completed - no new bill",
                    consumer_id=str(consumer_id),
                )

            return (downloaded, bill_id)

        except Exception as e:
            self.log.error(
                "Incremental bill download step failed",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise BrowserAutomationException(f"Incremental bill download failed: {str(e)}")
