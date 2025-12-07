"""
Bill sync service that combines login and bill download workflows.

This service provides an end-to-end flow for authenticating with MSEDCL
and downloading bills, managing the browser context across both operations.
"""

from datetime import datetime
from pathlib import Path
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.automation.browser import BrowserManager
from src.automation.captcha import CaptchaSolver
from src.automation.otp import OTPFetcher
from src.automation.session_manager import SessionManager
from src.automation.templates.msedcl import MSEDCLTemplate
from src.automation.bill_workflow import (
    download_bill_by_row_index,
    download_all_bills,
    UPLOADS_DIR,
)
from src.models.consumer import Consumer
from src.storage.supabase_client import SupabaseStorageClient
from src.utils.exceptions import (
    BillDownloadException,
    ConsumerNotFoundError,
    LoginException,
)

logger = structlog.get_logger(__name__)


class BillSyncService:
    """Service for syncing bills by logging in and downloading them."""

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
        captcha_solver: CaptchaSolver,
        otp_fetcher: OTPFetcher,
        storage_client: SupabaseStorageClient,
    ):
        """Initialize bill sync service.

        Args:
            db: Database session
            browser_manager: Browser manager instance
            session_manager: Session manager instance
            captcha_solver: CAPTCHA solver instance
            otp_fetcher: OTP fetcher instance
            storage_client: Supabase storage client instance
        """
        self.db = db
        self.browser_manager = browser_manager
        self.captcha_solver = captcha_solver
        self.otp_fetcher = otp_fetcher
        self.storage_client = storage_client
        self.session_manager = session_manager

    async def sync_bills_for_consumer(
        self,
        consumer_id: UUID,
        mobile_number: str,
    ) -> dict:
        """Sync bills for a consumer by logging in and downloading bills.

        This method:
        1. Logs into MSEDCL portal
        2. Navigates to bill history
        3. Downloads all available bills as PDFs
        4. Uploads PDFs to cloud storage
        5. Cleans up local files

        Args:
            consumer_id: UUID of the consumer
            mobile_number: Mobile number for OTP verification

        Returns:
            dict: Bill download result with storage_paths, bill_count, etc.

        Raises:
            ConsumerNotFoundError: If consumer not found in database
            LoginException: If login fails
            BillDownloadException: If bill download fails
        """
        log = logger.bind(consumer_id=str(consumer_id))
        log.info("Starting bill sync for consumer")

        # Get consumer from database
        consumer = await self.db.get(Consumer, consumer_id)
        if not consumer:
            raise ConsumerNotFoundError(f"Consumer with ID {consumer_id} not found")

        consumer_number = consumer.msedcl_consumer_id

        try:
            async with self.browser_manager.new_context() as context:
                page = await context.new_page()

                # Initialize template
                template = MSEDCLTemplate(
                    page=page,
                    consumer=consumer,
                    session_manager=self.session_manager,
                    log=log,
                    captcha_solver=self.captcha_solver,
                    otp_fetcher=self.otp_fetcher,
                )

                # Step 1: Login
                await template.login(consumer=consumer)
                log.info("Login successful, starting bill download")

                # Step 2: Navigate to bills page
                await template.navigate_to_bills()

                # Step 3: Get bill list
                bills = await template.get_available_bills()

                if not bills:
                    log.warning("No bills found for consumer")
                    return {
                        "success": True,
                        "message": "No bills available to download",
                        "bill_count": 0,
                        "consumer_number": consumer_number,
                    }

                log.info(f"Found {len(bills)} bills", bill_count=len(bills))

                # Step 4: Download all bills (aborts on first failure)
                downloaded_files = await download_all_bills(
                    page_helper=template.page,
                    consumer_no=consumer_number,
                    bills=bills,
                )

                log.info(
                    f"Downloaded {len(downloaded_files)} bills",
                    downloaded_count=len(downloaded_files),
                )

                # Step 5: Upload to cloud storage
                storage_paths = []
                for filepath in downloaded_files:
                    try:
                        # Parse bill month from filename
                        # Format: {consumer_no}_{bill_month}.pdf
                        bill_month = self._parse_bill_month_from_filename(filepath)

                        # Read PDF content
                        pdf_content = filepath.read_bytes()

                        # Upload to storage
                        storage_path = await self.storage_client.upload_bill_pdf(
                            consumer_id=consumer_id,
                            bill_month=bill_month,
                            pdf_content=pdf_content,
                        )

                        storage_paths.append(storage_path)
                        log.info(
                            "Bill uploaded to storage",
                            filepath=str(filepath),
                            storage_path=storage_path,
                        )

                    except Exception as e:
                        log.error(
                            "Failed to upload bill to storage",
                            filepath=str(filepath),
                            error=str(e),
                        )
                        # Continue uploading other bills
                        continue

                # Step 6: Cleanup local files
                self._cleanup_downloaded_files(downloaded_files)

                log.info(
                    "Bill sync completed",
                    total_bills=len(bills),
                    downloaded_count=len(downloaded_files),
                    uploaded_count=len(storage_paths),
                )

                return {
                    "success": True,
                    "storage_paths": storage_paths,
                    "bill_count": len(bills),
                    "downloaded_count": len(downloaded_files),
                    "uploaded_count": len(storage_paths),
                    "consumer_number": consumer_number,
                }

        except LoginException:
            log.error("Login failed during bill sync")
            raise
        except BillDownloadException:
            log.error("Bill download failed during bill sync")
            raise
        except Exception as e:
            log.error("Unexpected error during bill sync", error=str(e), exc_info=True)
            raise BillDownloadException(f"Bill sync failed: {str(e)}")

    def _parse_bill_month_from_filename(self, filepath: Path) -> datetime:
        """Parse bill month from downloaded filename.

        Expected format: {consumer_no}_{bill_month}.pdf
        Example: 576019001490_Oct-2025.pdf

        Args:
            filepath: Path to the downloaded PDF file

        Returns:
            datetime: Bill month as datetime (day=1)
        """
        try:
            # Get filename without extension
            filename = filepath.stem  # e.g., "576019001490_Oct-2025"

            # Split by underscore and get the bill month part
            parts = filename.split("_")
            if len(parts) >= 2:
                bill_month_str = parts[-1]  # e.g., "Oct-2025"

                # Replace hyphen with space for parsing
                bill_month_str = bill_month_str.replace("-", " ")

                # Parse the date
                return datetime.strptime(bill_month_str, "%b %Y").replace(day=1)

        except (ValueError, IndexError) as e:
            logger.warning(
                "Failed to parse bill month from filename, using current month",
                filepath=str(filepath),
                error=str(e),
            )

        # Fallback to current month
        return datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _cleanup_downloaded_files(self, files: list[Path]) -> None:
        """Remove downloaded files after upload.

        Args:
            files: List of file paths to remove
        """
        for filepath in files:
            try:
                if filepath.exists():
                    filepath.unlink()
                    logger.debug("Removed local file", filepath=str(filepath))
            except Exception as e:
                logger.warning(
                    "Failed to remove local file",
                    filepath=str(filepath),
                    error=str(e),
                )
