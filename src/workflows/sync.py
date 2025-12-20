"""Sync workflow: login → download latest bill only"""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Dict, List, Optional
from uuid import UUID

if TYPE_CHECKING:
    from src.worker.queue import JobQueue

from playwright.async_api import BrowserContext, Page
from sqlalchemy.ext.asyncio import AsyncSession

from src.automation.bill_templates.detector import TemplateDetector
from src.automation.browser import BrowserManager, PageHelper
from src.automation.captcha import CaptchaSolver
from src.automation.otp_service import OTPService
from src.automation.portal.bill_navigation import BillNavigation
from src.automation.portal.login_automation import LoginAutomation
from src.core.config import settings
from src.models.enums import WorkflowStage
from src.repositories.bill_repository import BillRepository
from src.repositories.consumer_repository import ConsumerRepository
from src.repositories.storage_repository import get_storage_repository
from src.utils.date_parser import parse_bill_date
from src.utils.exceptions import (
    BrowserAutomationException,
    ConsumerNotFoundError,
    LoginException,
)
from src.workflows.base import BaseWorkflow

# Directory for temporary bill downloads
UPLOADS_DIR = Path("./uploads")
UPLOADS_DIR.mkdir(exist_ok=True)


class SyncWorkflow(BaseWorkflow):
    """Incremental sync workflow for existing consumers.

    Flow:
    1. Check if sync is due (37-day cycle)
    2. Login to portal
    3. Navigate to bill dashboard
    4. Download latest bill only (first row)
    5. Upload PDF to storage
    6. Create bill record
    7. Update consumer.last_bill_date and last_sync_at
    """

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        captcha_solver: CaptchaSolver,
        otp_service: OTPService,
        job_id: Optional[UUID] = None,
        queue: Optional["JobQueue"] = None,
    ):
        """Initialize sync workflow.

        Args:
            db: Database session
            browser_manager: Browser manager instance
            captcha_solver: CAPTCHA solver instance
            otp_service: OTPService instance for IMAP IDLE-based OTP retrieval
            job_id: Optional job ID for stage tracking
            queue: Optional job queue for stage updates
        """
        super().__init__(job_id=job_id, queue=queue)
        self.db = db
        self.browser_manager = browser_manager
        self.captcha_solver = captcha_solver
        self.otp_service = otp_service

        # Initialize repositories
        self.consumer_repo = ConsumerRepository(db)
        self.bill_repo = BillRepository(db)
        self.storage_repo = get_storage_repository()

        # Initialize automation classes
        self.login_automation = LoginAutomation(captcha_solver, otp_service)
        self.bill_navigation = BillNavigation()
        self.template_detector = TemplateDetector()

    async def execute(
        self,
        consumer_id: UUID,
    ) -> Dict:
        """Execute sync workflow for existing consumer.

        Args:
            consumer_id: Consumer UUID

        Returns:
            Dictionary with keys:
                - success: bool
                - consumer_id: UUID
                - message: str
                - bill_downloaded: bool
                - skipped: bool (if sync not due)
                - reason: str (if skipped)

        Raises:
            ConsumerNotFoundError: If consumer not found
            LoginException: If login fails
            BrowserAutomationException: If bill download fails
        """
        self._log_workflow_start("Sync", consumer_id=str(consumer_id))

        context: Optional[BrowserContext] = None
        downloaded_files: List[Path] = []

        try:
            # Update stage: started
            await self._update_stage(WorkflowStage.SYNC_STARTED.value)

            # STEP 1: Check if sync is due
            self.log.info("Step 1: Checking if sync is due")

            consumer = await self.consumer_repo.get_by_id(consumer_id)
            if not consumer:
                raise ConsumerNotFoundError(f"Consumer {consumer_id} not found")

            if not self._is_sync_due(consumer.last_bill_date):
                self.log.info(
                    "Sync not due yet",
                    last_bill_date=str(consumer.last_bill_date),
                )
                # Update last_sync_at even though we skipped
                await self._update_last_sync(consumer_id)
                await self._update_stage(WorkflowStage.SYNC_SKIPPED.value)

                return {
                    "success": True,
                    "consumer_id": str(consumer_id),
                    "message": "Sync not due yet (37-day cycle)",
                    "bill_downloaded": False,
                    "skipped": True,
                    "reason": "Too early for new bill",
                }

            await self._update_stage(WorkflowStage.SYNC_CHECK_PASSED.value)

            # STEP 2: Login to portal
            self.log.info("Step 2: Logging in to portal")
            async with self.browser_manager.new_context() as context:
                page = await context.new_page()

                await self._execute_login_with_retries(
                    page=page,
                    login_name=consumer.login_name,
                    password=consumer.password_encrypted,
                )
                await self._update_stage(WorkflowStage.SYNC_LOGIN_COMPLETED.value)
                self.log.info("Login successful")

                # STEP 3: Navigate to bills
                self.log.info("Step 3: Navigating to bill dashboard")
                await self.bill_navigation.navigate_to_dashboard(page)
                await self.bill_navigation.select_consumer(page)

                # STEP 4: Extract bill list (first bill only)
                self.log.info("Step 4: Checking for latest bill")
                bills = await self.bill_navigation.extract_bill_list(page)

                if not bills:
                    self.log.warning("No bills found")
                    await self._update_last_sync(consumer_id)
                    return {
                        "success": True,
                        "consumer_id": str(consumer_id),
                        "message": "No bills available",
                        "bill_downloaded": False,
                        "skipped": False,
                    }

                # Get ONLY the latest bill (first row)
                latest_bill = bills[0]
                bill_date = parse_bill_date(latest_bill["bill_month"])

                # Check if it's actually new
                if consumer.last_bill_date and bill_date <= consumer.last_bill_date:
                    self.log.info(
                        "No new bill available",
                        last_bill_date=str(consumer.last_bill_date),
                        latest_bill_date=str(bill_date),
                    )
                    await self._update_last_sync(consumer_id)
                    return {
                        "success": True,
                        "consumer_id": str(consumer_id),
                        "message": "No new bill available",
                        "bill_downloaded": False,
                        "skipped": False,
                    }

                # Check if already downloaded
                if await self.bill_repo.exists(consumer_id, bill_date):
                    self.log.info(
                        "Bill already exists in database",
                        bill_date=str(bill_date),
                    )
                    await self._update_last_sync(consumer_id)
                    return {
                        "success": True,
                        "consumer_id": str(consumer_id),
                        "message": "Bill already downloaded",
                        "bill_downloaded": False,
                        "skipped": False,
                    }

                # STEP 5: Download latest bill
                self.log.info(
                    "Step 5: Downloading latest bill",
                    bill_month=latest_bill["bill_month"],
                )
                page_helper = PageHelper(page, self.log)

                filepath = await self._download_single_bill(
                    page_helper=page_helper,
                    bill=latest_bill,
                    consumer_number=consumer.msedcl_consumer_id,
                )
                downloaded_files.append(filepath)
                await self._update_stage(WorkflowStage.SYNC_BILL_DOWNLOADED.value)

            # STEP 6: Upload to storage and create DB record
            self.log.info("Step 6: Uploading bill to storage")
            bill_id = await self._upload_and_save_bill(
                consumer_id=consumer_id,
                filepath=filepath,
            )
            await self._update_stage(WorkflowStage.SYNC_BILL_UPLOADED.value)

            # STEP 6.5: Enforce 12-bill rolling window (delete oldest PDFs from storage)
            await self._enforce_storage_rolling_window(consumer_id, max_bills=12)

            # STEP 7: Update consumer last_bill_date
            await self.consumer_repo.update(
                consumer_id,
                {
                    "last_bill_date": bill_date,
                    "last_sync_at": datetime.utcnow(),
                },
            )

            await self._update_stage(WorkflowStage.SYNC_COMPLETED.value)
            self._log_workflow_complete(
                "Sync",
                consumer_id=str(consumer_id),
                bill_downloaded=True,
            )

            return {
                "success": True,
                "consumer_id": str(consumer_id),
                "message": "Sync successful, latest bill downloaded",
                "bill_downloaded": True,
                "bill_id": str(bill_id) if bill_id else None,
                "skipped": False,
            }

        except (ConsumerNotFoundError, LoginException) as e:
            self._log_workflow_error("Sync", e, consumer_id=str(consumer_id))
            raise

        except Exception as e:
            self._log_workflow_error(
                "Sync",
                e,
                consumer_id=str(consumer_id),
            )
            raise LoginException(f"Sync workflow failed: {str(e)}")

        finally:
            # Cleanup
            await self._cleanup(context, downloaded_files)

    def _is_sync_due(
        self,
        last_bill_date: Optional[date],
        days_threshold: int = 37,
    ) -> bool:
        """Check if sync is due based on last bill date.

        Args:
            last_bill_date: Date of last downloaded bill
            days_threshold: Number of days before new bill expected (37 = monthly + buffer)

        Returns:
            True if sync is due, False otherwise
        """
        if last_bill_date is None:
            # No bills yet, sync is due
            return True

        cutoff_date = date.today() - timedelta(days=days_threshold)
        is_due = last_bill_date <= cutoff_date

        self.log.debug(
            "Sync due check",
            last_bill_date=str(last_bill_date),
            cutoff_date=str(cutoff_date),
            is_due=is_due,
        )

        return is_due

    async def _update_last_sync(self, consumer_id: UUID) -> None:
        """Update consumer last_sync_at timestamp.

        Args:
            consumer_id: Consumer UUID
        """
        await self.consumer_repo.update(
            consumer_id, {"last_sync_at": datetime.utcnow()}
        )

    async def _execute_login_with_retries(
        self,
        page: Page,
        login_name: str,
        password: str,
        email: str = None,
        max_captcha_attempts: int = 3,
        max_otp_attempts: int = 3,
    ) -> None:
        """Execute login with CAPTCHA and OTP retries.

        Uses OTPService with IMAP IDLE for OTP retrieval.

        Args:
            page: Playwright Page instance
            login_name: Login username
            password: Password
            email: Email address for OTP (defaults to settings.GMAIL_ACCOUNT)
            max_captcha_attempts: Maximum CAPTCHA retry attempts
            max_otp_attempts: Maximum OTP retry attempts

        Raises:
            LoginException: If login fails after all retries
        """
        email = email or settings.GMAIL_ACCOUNT

        await self.login_automation.navigate_to_portal(page)
        await self.login_automation.fill_credentials(page, login_name, password)

        # CAPTCHA retry loop
        for captcha_attempt in range(1, max_captcha_attempts + 1):
            self.log.info(f"CAPTCHA attempt {captcha_attempt}/{max_captcha_attempts}")

            try:
                captcha_solution = await self.login_automation.solve_captcha(page)
                # generate_otp now connects to IMAP and marks watermark internally
                otp_generated = await self.login_automation.generate_otp(
                    page, captcha_solution, email
                )

                if otp_generated:
                    # CAPTCHA accepted, now try OTP
                    break
                else:
                    self.log.warning("Invalid CAPTCHA, retrying")
                    if captcha_attempt >= max_captcha_attempts:
                        raise LoginException(
                            "CAPTCHA validation failed after all retries"
                        )
            except Exception as e:
                if captcha_attempt >= max_captcha_attempts:
                    raise
                self.log.warning(f"CAPTCHA error: {e}, retrying")

        # Fetch OTP from email using IMAP IDLE (watermark already set)
        otp = await self.login_automation.fetch_otp(email)

        # OTP retry loop
        for otp_attempt in range(1, max_otp_attempts + 1):
            self.log.info(f"OTP attempt {otp_attempt}/{max_otp_attempts}")

            otp_accepted = await self.login_automation.submit_otp(page, otp)

            if otp_accepted:
                self.log.info("Login successful")
                return
            else:
                self.log.warning("Invalid OTP")
                if otp_attempt >= max_otp_attempts:
                    raise LoginException("OTP validation failed after all retries")

                # For retry, re-fetch the same OTP (already in inbox)
                otp = await self.login_automation.fetch_otp(email)

        raise LoginException("Login failed after all retries")

    async def _download_single_bill(
        self,
        page_helper: PageHelper,
        bill: Dict,
        consumer_number: str,
    ) -> Path:
        """Download a single bill by clicking download icon.

        Args:
            page_helper: PageHelper instance
            bill: Bill metadata dict (from extract_bill_list)
            consumer_number: Consumer number for filename

        Returns:
            Path to downloaded PDF file
        """
        # Get the row
        rows = await page_helper.page.query_selector_all(
            "table#grdCustBillingDetails tbody tr"
        )
        row = rows[bill["row_index"]]

        # Find download icon
        download_icon = None
        for selector in [
            "img[src*='ieicon']",
            "img[title='View/Download']",
            "img[onclick*='popUpPrintBillHTML']",
        ]:
            download_icon = await row.query_selector(selector)
            if download_icon:
                break

        if not download_icon:
            raise BrowserAutomationException("Download icon not found")

        # Click icon and wait for new tab
        context = page_helper.page.context
        async with context.expect_page(timeout=15000) as new_page_info:
            await download_icon.click()

        bill_popup = await new_page_info.value

        try:
            # Use TemplateDetector to detect and download
            filepath = await self.template_detector.detect_and_download(
                page=bill_popup,
                consumer_no=consumer_number,
                bill_month=bill["bill_month"],
                uploads_dir=UPLOADS_DIR,
            )

            return filepath

        finally:
            await bill_popup.close()

    async def _upload_and_save_bill(
        self,
        consumer_id: UUID,
        filepath: Path,
    ) -> Optional[UUID]:
        """Upload PDF to storage and create bill record.

        Args:
            consumer_id: Consumer UUID
            filepath: Downloaded PDF file path

        Returns:
            Created bill ID or None if failed
        """
        try:
            # Parse bill month from filename (format: {consumer_no}_{month}.pdf)
            filename = filepath.stem  # Remove .pdf
            month_str = filename.split("_", 1)[1]  # Get "Oct-2025" part
            bill_month = parse_bill_date(month_str)

            # Read PDF content
            pdf_content = filepath.read_bytes()

            # Upload to storage
            storage_path = await self.storage_repo.upload_bill_pdf(
                consumer_id=consumer_id,
                bill_month=bill_month,
                pdf_content=pdf_content,
            )

            # Create bill record
            bill = await self.bill_repo.create(
                {
                    "consumer_id": consumer_id,
                    "bill_number": f"{consumer_id}_{bill_month.strftime('%Y%m')}",
                    "bill_date": bill_month,
                    "due_date": bill_month,  # Simplified - parse from bill metadata later
                    "billing_period_start": bill_month,
                    "billing_period_end": bill_month,
                    "energy_charges": 0,
                    "fixed_charges": 0,
                    "taxes": 0,
                    "total_amount": 0,
                    "pdf_url": storage_path,
                    "pdf_size": len(pdf_content),
                    "status": "downloaded",
                }
            )
            self.log.info(f"Bill saved: {bill.bill_number}")

            # Create parsing job for the new bill
            parsing_job_id = await self._create_parsing_job(consumer_id, bill.id)
            if parsing_job_id:
                self.log.info(
                    f"Created parsing job {parsing_job_id} for bill {bill.id}",
                    bill_id=str(bill.id),
                    parsing_job_id=str(parsing_job_id),
                )

            # Delete local file after successful upload
            filepath.unlink()

            return bill.id

        except Exception as e:
            self.log.error(
                f"Failed to upload bill {filepath}",
                error=str(e),
                exc_info=True,
            )
            return None

    async def _create_parsing_job(
        self,
        consumer_id: UUID,
        bill_id: UUID,
    ) -> Optional[UUID]:
        """Create a parsing job for a newly uploaded bill.

        Args:
            consumer_id: Consumer UUID
            bill_id: Bill UUID

        Returns:
            Created job UUID or None if creation failed
        """
        from uuid import uuid4

        from sqlalchemy import insert

        from src.models.enums import JobStatus, JobType
        from src.models.tables import jobs

        try:
            job_id = uuid4()

            insert_stmt = insert(jobs).values(
                id=job_id,
                type=JobType.PARSING.value,
                consumer_id=consumer_id,
                bill_id=bill_id,
                status=JobStatus.PENDING.value,
                priority=1,
                attempt=0,
            )

            await self.db.execute(insert_stmt)
            await self.db.commit()

            return job_id

        except Exception as e:
            self.log.error(
                "Failed to create parsing job",
                bill_id=str(bill_id),
                error=str(e),
            )
            await self.db.rollback()
            return None

    async def _cleanup(
        self,
        context: Optional[BrowserContext],
        downloaded_files: List[Path],
    ) -> None:
        """Cleanup browser context and local files.

        Args:
            context: Browser context to close
            downloaded_files: List of local files to delete
        """
        if context:
            try:
                await context.close()
            except Exception as e:
                self.log.warning(f"Failed to close browser context: {e}")

        for filepath in downloaded_files:
            try:
                if filepath.exists():
                    filepath.unlink()
            except Exception as e:
                self.log.warning(f"Failed to delete file {filepath}: {e}")

    async def _enforce_storage_rolling_window(
        self,
        consumer_id: UUID,
        max_bills: int = 12,
    ) -> int:
        """Enforce rolling window by deleting oldest PDFs from storage.

        Keeps only the most recent `max_bills` PDFs in storage.
        Bill records are kept in database (only storage_path is cleared).

        Args:
            consumer_id: Consumer UUID
            max_bills: Maximum number of PDFs to keep in storage (default: 12)

        Returns:
            Number of PDFs deleted from storage
        """
        try:
            # Get bills older than the most recent max_bills that still have storage
            bills_to_cleanup = await self.bill_repo.get_oldest_with_storage(
                consumer_id, skip_count=max_bills
            )

            if not bills_to_cleanup:
                self.log.debug(
                    "No bills to cleanup for rolling window",
                    consumer_id=str(consumer_id),
                    max_bills=max_bills,
                )
                return 0

            deleted_count = 0
            for bill in bills_to_cleanup:
                try:
                    # Delete PDF from storage
                    if bill.storage_path:
                        await self.storage_repo.delete_bill_pdf(bill.storage_path)

                        # Clear storage path in database (keep bill record)
                        await self.bill_repo.clear_storage_path(bill.id)

                        deleted_count += 1
                        self.log.info(
                            "Deleted old bill PDF from storage",
                            bill_id=str(bill.id),
                            bill_date=str(bill.bill_date),
                            storage_path=bill.storage_path,
                        )
                except Exception as e:
                    self.log.warning(
                        "Failed to delete old bill PDF",
                        bill_id=str(bill.id),
                        error=str(e),
                    )

            self.log.info(
                "Rolling window cleanup completed",
                consumer_id=str(consumer_id),
                deleted_count=deleted_count,
                max_bills=max_bills,
            )

            return deleted_count

        except Exception as e:
            self.log.error(
                "Failed to enforce storage rolling window",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            return 0
