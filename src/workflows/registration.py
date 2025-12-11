"""Registration workflow: register → login → download all bills (same session)"""

from datetime import datetime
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
from src.automation.portal.registration_automation import RegistrationAutomation
from src.automation.session_manager import SessionManager
from src.core.config import settings
from src.models.enums import ConsumerStatus
from src.repositories.bill_repository import BillRepository
from src.repositories.consumer_repository import ConsumerRepository
from src.repositories.storage_repository import get_storage_repository
from src.utils.date_parser import parse_bill_date
from src.utils.exceptions import (
    BrowserAutomationException,
    DuplicateConsumerError,
    LoginException,
)
from src.utils.login_name import generate_unique_login_name
from src.workflows.base import BaseWorkflow

# Directory for temporary bill downloads
UPLOADS_DIR = Path("./uploads")
UPLOADS_DIR.mkdir(exist_ok=True)


class RegistrationWorkflow(BaseWorkflow):
    """Complete registration workflow for new consumers.

    Flow:
    1. Create consumer record in database
    2. Register on MSEDCL portal (with OTP)
    3. Login to portal (same session - no new browser)
    4. Navigate to bill dashboard
    5. Download ALL bills
    6. Upload PDFs to storage
    7. Create bill records in database
    8. Update consumer status to ACTIVE

    All steps use the SAME browser context (no session restore needed).
    """

    def __init__(
        self,
        db: AsyncSession,
        browser_manager: BrowserManager,
        session_manager: SessionManager,
        captcha_solver: CaptchaSolver,
        otp_fetcher: OTPFetcher,
    ):
        """Initialize registration workflow.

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
        self.registration_automation = RegistrationAutomation(otp_fetcher)
        self.login_automation = LoginAutomation(captcha_solver, otp_fetcher)
        self.bill_navigation = BillNavigation()
        self.template_detector = TemplateDetector()

    async def execute_with_consumer(
        self,
        consumer_id: UUID,
    ) -> Dict:
        """Execute registration workflow with existing consumer.

        Args:
            consumer_id: Consumer UUID (consumer already created by API)

        Returns:
            Dictionary with keys:
                - success: bool
                - consumer_id: UUID
                - message: str
                - bills_downloaded: int
                - bills_failed: int

        Raises:
            ConsumerNotFoundError: If consumer not found
            LoginException: If registration/login fails
            BrowserAutomationException: If bill download fails
        """
        # Get existing consumer
        consumer = await self.consumer_repo.get_by_id(consumer_id)
        if not consumer:
            raise ConsumerNotFoundError(f"Consumer {consumer_id} not found")

        consumer_number = consumer.msedcl_consumer_id
        login_name = consumer.login_name
        password = consumer.password_encrypted
        email = consumer.email_assigned

        # Get mobile number from consumer record, or generate one if not available
        mobile_number = consumer.mobile_number
        if not mobile_number:
            from src.utils.login_name import generate_mobile_number

            mobile_number = generate_mobile_number()
            # Update consumer record with generated mobile number
            await self.consumer_repo.update(
                consumer_id, {"mobile_number": mobile_number}
            )
            self.log.info(f"Generated mobile number for consumer: {mobile_number}")

        self._log_workflow_start(
            "Registration",
            consumer_number=consumer_number,
            consumer_id=str(consumer_id),
        )

        return await self._execute_registration_steps(
            consumer_id=consumer_id,
            consumer_number=consumer_number,
            login_name=login_name,
            password=password,
            email=email,
            mobile_number=mobile_number,
        )

    async def execute(
        self,
        consumer_number: str,
    ) -> Dict:
        """Execute complete registration workflow (creates consumer first).

        Args:
            consumer_number: MSEDCL consumer number (12 digits)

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
        self._log_workflow_start("Registration", consumer_number=consumer_number)

        consumer_id = None
        context: Optional[BrowserContext] = None
        downloaded_files: List[Path] = []

        try:
            # STEP 1: Create consumer record
            self.log.info("Step 1: Creating consumer record")

            # Check for duplicates
            existing = await self.consumer_repo.get_by_consumer_number(consumer_number)
            if existing:
                raise DuplicateConsumerError(
                    f"Consumer {consumer_number} already exists"
                )

            # Generate credentials
            login_name = await generate_unique_login_name(self.db, consumer_number)
            password = settings.DEFAULT_PASSWORD

            # Always generate a mobile number
            from src.utils.login_name import generate_mobile_number

            mobile_number = generate_mobile_number()

            email = settings.GMAIL_ACCOUNT

            consumer = await self.consumer_repo.create(
                {
                    "msedcl_consumer_id": consumer_number,
                    "login_name": login_name,
                    "password_encrypted": password,
                    "email_assigned": email,
                    "mobile_number": mobile_number,  # Store generated mobile number
                    "status": ConsumerStatus.PENDING,
                }
            )
            consumer_id = consumer.id
            self.log.info(
                "Consumer record created",
                consumer_id=str(consumer_id),
                mobile_number=mobile_number,
            )

            return await self._execute_registration_steps(
                consumer_id=consumer_id,
                consumer_number=consumer_number,
                login_name=login_name,
                password=password,
                email=email,
                mobile_number=mobile_number,
            )

        except DuplicateConsumerError:
            raise
        except Exception as e:
            self._log_workflow_error(
                "Registration",
                e,
                consumer_number=consumer_number,
                consumer_id=str(consumer_id) if consumer_id else None,
            )

            # Update consumer status to FAILED
            if consumer_id:
                try:
                    await self.consumer_repo.update(
                        consumer_id,
                        {
                            "status": ConsumerStatus.FAILED,
                            "failure_reason": str(e)[:500],
                        },
                    )
                except Exception:
                    pass

            raise LoginException(f"Registration workflow failed: {str(e)}")

    async def _execute_registration_steps(
        self,
        consumer_id: UUID,
        consumer_number: str,
        login_name: str,
        password: str,
        email: str,
        mobile_number: str,
    ) -> Dict:
        """Execute registration steps (portal registration, login, bill download).

        Args:
            consumer_id: Consumer UUID
            consumer_number: MSEDCL consumer number
            login_name: Login username
            password: Password
            email: Email address
            mobile_number: Mobile number for registration

        Returns:
            Dictionary with registration results
        """
        from src.core.config import settings
        from src.utils.exceptions import ConsumerNotFoundError

        context: Optional[BrowserContext] = None
        downloaded_files: List[Path] = []

        try:
            # STEP 2: Create browser context (used for ALL subsequent steps)
            self.log.info("Step 2: Creating browser context")
            async with self.browser_manager.new_context() as context:
                page = await context.new_page()

                # STEP 3: Portal registration
                self.log.info(
                    "Step 3: Registering on portal", mobile_number=mobile_number
                )
                await self.registration_automation.navigate_to_portal(page)
                await self.registration_automation.fill_and_submit_form(
                    page=page,
                    consumer_number=consumer_number,
                    mobile_number=mobile_number,
                    email=email,
                    login_name=login_name,
                    password=password,
                )

                await self.consumer_repo.update(
                    consumer_id, {"status": ConsumerStatus.ACTIVE}
                )
                self.log.info("Portal registration complete")

                # STEP 4: Login (SAME PAGE, SAME SESSION!)
                self.log.info("Step 4: Logging in to portal")
                await self._execute_login_with_retries(page, login_name, password)

                # Save session for future use
                await self.session_manager.save_session(consumer_id, context)
                await self.consumer_repo.update(
                    consumer_id, {"status": ConsumerStatus.ACTIVE}
                )
                self.log.info("Login complete, session saved")

                # STEP 5: Download ALL bills
                self.log.info("Step 5: Downloading bills")
                downloaded_files = await self._download_all_bills(
                    page=page,
                    consumer_number=consumer_number,
                )
                self.log.info(f"Downloaded {len(downloaded_files)} bills")

            # STEP 6: Upload to storage and create DB records
            self.log.info("Step 6: Uploading bills to storage")
            bills_created = await self._upload_and_save_bills(
                consumer_id=consumer_id,
                downloaded_files=downloaded_files,
            )

            # STEP 7: Update last_bill_date
            if bills_created:
                latest_bill = await self.bill_repo.get_latest_for_consumer(consumer_id)
                if latest_bill:
                    await self.consumer_repo.update(
                        consumer_id, {"last_bill_date": latest_bill.bill_date}
                    )

            self._log_workflow_complete(
                "Registration",
                consumer_id=str(consumer_id),
                bills_downloaded=len(bills_created),
            )

            return {
                "success": True,
                "consumer_id": str(consumer_id),
                "message": "Registration successful",
                "bills_downloaded": len(bills_created),
                "bills_failed": len(downloaded_files) - len(bills_created),
            }

        except Exception as e:
            self._log_workflow_error(
                "Registration",
                e,
                consumer_number=consumer_number,
                consumer_id=str(consumer_id),
            )

            # Update consumer status to FAILED
            try:
                await self.consumer_repo.update(
                    consumer_id,
                    {
                        "status": ConsumerStatus.FAILED,
                        "failure_reason": str(e)[:500],
                    },
                )
            except Exception:
                pass

            raise LoginException(f"Registration workflow failed: {str(e)}")

        finally:
            # Cleanup: close browser and delete local files
            await self._cleanup(context, downloaded_files)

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
                        raise LoginException(
                            "CAPTCHA validation failed after all retries"
                        )
            except Exception as e:
                if captcha_attempt >= max_captcha_attempts:
                    raise
                self.log.warning(f"CAPTCHA error: {e}, retrying")

        # Fetch OTP from email (use timestamp from when OTP was generated)
        otp = await self.login_automation.fetch_otp(
            settings.GMAIL_ACCOUNT, timestamp=otp_timestamp
        )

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
                otp = await self.login_automation.fetch_otp(
                    settings.GMAIL_ACCOUNT, timestamp=otp_timestamp
                )

        raise LoginException("Login failed after all retries")

    async def _download_all_bills(
        self,
        page: Page,
        consumer_number: str,
    ) -> List[Path]:
        """Download all bills for consumer.

        Args:
            page: Logged-in Playwright Page instance
            consumer_number: Consumer number for filename

        Returns:
            List of paths to downloaded PDF files
        """
        downloaded = []

        try:
            # Navigate to bill dashboard
            await self.bill_navigation.navigate_to_dashboard(page)
            await self.bill_navigation.select_consumer(page)

            # Extract bill list
            bills = await self.bill_navigation.extract_bill_list(page)

            if not bills:
                self.log.warning("No bills found for consumer")
                return []

            self.log.info(f"Found {len(bills)} bills to download")

            # Download each bill
            page_helper = PageHelper(page, self.log)
            for bill in bills:
                if not bill.get("has_download_icon"):
                    self.log.warning(
                        f"Bill {bill['bill_month']} has no download icon, skipping"
                    )
                    continue

                try:
                    filepath = await self._download_single_bill(
                        page_helper=page_helper,
                        bill=bill,
                        consumer_number=consumer_number,
                    )
                    downloaded.append(filepath)
                    self.log.info(f"Downloaded bill: {bill['bill_month']}")
                except Exception as e:
                    self.log.error(
                        f"Failed to download bill {bill['bill_month']}",
                        error=str(e),
                    )
                    # Continue to next bill (don't abort)

            return downloaded

        except Exception as e:
            self.log.error("Bill download failed", error=str(e), exc_info=True)
            return downloaded  # Return what we have so far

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

    async def _upload_and_save_bills(
        self,
        consumer_id: UUID,
        downloaded_files: List[Path],
    ) -> List[UUID]:
        """Upload PDFs to storage and create bill records.

        Args:
            consumer_id: Consumer UUID
            downloaded_files: List of downloaded PDF file paths

        Returns:
            List of created bill IDs
        """
        created_bills = []

        for filepath in downloaded_files:
            try:
                # Parse bill month from filename (format: {consumer_no}_{month}.pdf)
                filename = filepath.stem  # Remove .pdf
                month_str = filename.split("_", 1)[1]  # Get "Oct-2025" part
                bill_month = parse_bill_date(month_str)

                # Check if bill already exists
                if await self.bill_repo.exists(consumer_id, bill_month):
                    self.log.info(f"Bill for {month_str} already exists, skipping")
                    continue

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

                created_bills.append(bill.id)
                self.log.info(f"Bill saved: {bill.bill_number}")

                # Delete local file after successful upload
                filepath.unlink()

            except Exception as e:
                self.log.error(
                    f"Failed to upload bill {filepath}",
                    error=str(e),
                    exc_info=True,
                )

        return created_bills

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
