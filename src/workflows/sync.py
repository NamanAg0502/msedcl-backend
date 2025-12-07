"""Sync workflow: login → download latest bill only"""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from uuid import UUID

from playwright.async_api import BrowserContext, Page
from sqlalchemy.ext.asyncio import AsyncSession

from src.automation.bill_templates.detector import TemplateDetector
from src.automation.browser import BrowserManager, PageHelper
from src.automation.captcha import CaptchaSolver
from src.automation.otp import OTPFetcher
from src.automation.portal.bill_navigation import BillNavigation
from src.automation.portal.login_automation import LoginAutomation
from src.automation.session_manager import SessionManager
from src.core.config import settings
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
    4. Download LATEST bill only (first row)
    5. Upload PDF to storage
    6. Create bill record
    7. Update consumer.last_bill_date and last_sync_at

    Optimizations:
    - Checks sync cycle BEFORE login (saves resources)
    - Downloads only first bill (not all)
    - Skips if bill already exists in DB
    """

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
        captcha_solver: CaptchaSolver,
        otp_fetcher: OTPFetcher,
    ):
        """Initialize sync workflow.

        Args:
            db: Database session
            browser_manager: Browser manager instance
            session_manager: Session manager instance
            captcha_solver: CAPTCHA solver instance
            otp_fetcher: OTP fetcher instance
        """
        super().__init__()
        self.db = db
        self.browser_manager = browser_manager
        self.session_manager = session_manager
        self.captcha_solver = captcha_solver
        self.otp_fetcher = otp_fetcher

        # Initialize repositories
        self.consumer_repo = ConsumerRepository(db)
        self.bill_repo = BillRepository(db)
        self.storage_repo = get_storage_repository()

        # Initialize automation classes
        self.login_automation = LoginAutomation(captcha_solver, otp_fetcher)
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

                return {
                    "success": True,
                    "consumer_id": str(consumer_id),
                    "message": "Sync not due yet (37-day cycle)",
                    "bill_downloaded": False,
                    "skipped": True,
                    "reason": "Too early for new bill",
                }

            # STEP 2: Login to portal
            self.log.info("Step 2: Logging in to portal")
            async with self.browser_manager.new_context() as context:
                page = await context.new_page()

                await self._execute_login_with_retries(
                    page=page,
                    login_name=consumer.login_name,
                    password=consumer.password_encrypted,
                )

                # Save/update session
                await self.session_manager.save_session(consumer_id, context)
                self.log.info("Login successful, session saved")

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
                self.log.info("Step 5: Downloading latest bill", bill_month=latest_bill["bill_month"])
                page_helper = PageHelper(page, self.log)

                filepath = await self._download_single_bill(
                    page_helper=page_helper,
                    bill=latest_bill,
                    consumer_number=consumer.msedcl_consumer_id,
                )
                downloaded_files.append(filepath)

            # STEP 6: Upload to storage and create DB record
            self.log.info("Step 6: Uploading bill to storage")
            bill_id = await self._upload_and_save_bill(
                consumer_id=consumer_id,
                filepath=filepath,
            )

            # STEP 7: Update consumer last_bill_date
            await self.consumer_repo.update(
                consumer_id,
                {
                    "last_bill_date": bill_date,
                    "last_sync_at": datetime.utcnow(),
                }
            )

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
            consumer_id,
            {"last_sync_at": datetime.utcnow()}
        )

    async def _execute_login_with_retries(
        self,
        page: Page,
        login_name: str,
        password: str,
        max_captcha_attempts: int = 3,
        max_otp_attempts: int = 3,
    ) -> None:
        """Execute login with CAPTCHA and OTP retries.

        Args:
            page: Playwright Page instance
            login_name: Login username
            password: Password
            max_captcha_attempts: Maximum CAPTCHA retry attempts
            max_otp_attempts: Maximum OTP retry attempts

        Raises:
            LoginException: If login fails after all retries
        """
        await self.login_automation.navigate_to_portal(page)
        await self.login_automation.fill_credentials(page, login_name, password)

        # CAPTCHA retry loop
        otp_timestamp = None
        for captcha_attempt in range(1, max_captcha_attempts + 1):
            self.log.info(f"CAPTCHA attempt {captcha_attempt}/{max_captcha_attempts}")

            try:
                captcha_solution = await self.login_automation.solve_captcha(page)
                otp_generated, otp_timestamp = await self.login_automation.generate_otp(
                    page, captcha_solution
                )

                if otp_generated:
                    # CAPTCHA accepted, now try OTP
                    break
                else:
                    self.log.warning("Invalid CAPTCHA, retrying")
                    if captcha_attempt >= max_captcha_attempts:
                        raise LoginException("CAPTCHA validation failed after all retries")
            except Exception as e:
                if captcha_attempt >= max_captcha_attempts:
                    raise
                self.log.warning(f"CAPTCHA error: {e}, retrying")

        # Fetch OTP from email (use timestamp from when OTP was generated)
        otp = await self.login_automation.fetch_otp(settings.GMAIL_ACCOUNT, timestamp=otp_timestamp)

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

                # Fetch new OTP for next attempt (use same timestamp - same OTP email)
                otp = await self.login_automation.fetch_otp(settings.GMAIL_ACCOUNT, timestamp=otp_timestamp)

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
            bill = await self.bill_repo.create({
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
            })

            self.log.info(f"Bill saved: {bill.bill_number}")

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
