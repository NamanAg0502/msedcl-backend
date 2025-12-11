"""Job processor for executing automation workflows"""

import traceback
from typing import Optional
from uuid import UUID

from src.worker.queue import JobQueue
from src.automation.browser import BrowserManager
from src.core.config import Settings
from src.core.logging import get_logger
from src.core.database import DatabaseManager
from src.models.enums import JobType, ErrorType
from src.workflows.registration import RegistrationWorkflow
from src.workflows.sync import SyncWorkflow
from src.utils.exceptions import (
    CAPTCHAException,
    LoginException,
    BrowserAutomationException,
    StorageException,
    ConsumerNotFoundError,
)

logger = get_logger(__name__)


class JobProcessor:
    """Processes jobs from the queue"""

    def __init__(
        self,
        queue: JobQueue,
        browser_manager: BrowserManager,
        db_manager: DatabaseManager,
        settings: Settings,
    ):
        self.queue = queue
        self.browser = browser_manager
        self.db_manager = db_manager
        self.settings = settings
        self.log = logger

    async def process(self, job: dict) -> None:
        """
        Process a single job.
        - Dispatch to registration or sync handler
        - Handle all exceptions, classify errors
        - Update job status appropriately
        """
        job_id = job["id"]
        job_type = job["type"]

        try:
            self.log.info(
                f"Processing job {job_id}",
                extra={
                    "job_id": str(job_id),
                    "job_type": job_type,
                    "consumer_id": str(job["consumer_id"]),
                    "attempt": job["attempt"],
                },
            )

            # Dispatch to appropriate handler
            if job_type == JobType.REGISTRATION.value:
                await self.process_registration(job)
            elif job_type == JobType.SYNC.value:
                await self.process_sync(job)
            else:
                raise ValueError(f"Unknown job type: {job_type}")

            # Mark job as completed
            await self.queue.complete(job_id)

            self.log.info(
                f"Job {job_id} completed successfully",
                extra={"job_id": str(job_id)},
            )

        except Exception as e:
            # Classify error
            error_type, error_code, permanent = self.classify_error(e)

            # Get stack trace
            stack_trace = traceback.format_exc()

            # Handle failure
            await self.queue.fail(
                job_id=job_id,
                error_type=error_type,
                error_code=error_code,
                error_message=str(e),
                stack_trace=stack_trace,
                permanent=permanent,
            )

            self.log.error(
                f"Job {job_id} failed: {error_code}",
                extra={
                    "job_id": str(job_id),
                    "error_type": error_type,
                    "error_code": error_code,
                    "permanent": permanent,
                },
                exc_info=True,
            )

    async def process_registration(self, job: dict) -> None:
        """
        Execute registration workflow using RegistrationWorkflow.
        This handles the complete consumer registration process including
        browser automation, CAPTCHA solving, OTP handling, and bill downloads.
        """
        job_id = job["id"]
        consumer_id = job["consumer_id"]

        self.log.info(
            f"Starting registration for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # Get database session
        async with self.db_manager.get_session() as db:
            # Get consumer by ID to retrieve consumer_number
            from src.repositories.consumer_repository import ConsumerRepository

            consumer_repo = ConsumerRepository(db)
            consumer = await consumer_repo.get_by_id(consumer_id)

            if not consumer:
                raise ConsumerNotFoundError(f"Consumer {consumer_id} not found")

            consumer_number = consumer.msedcl_consumer_id

            # Initialize workflow dependencies
            from src.automation.session_manager import SessionManager
            from src.automation.captcha import CaptchaSolver
            from src.automation.otp import OTPFetcher

            session_manager = SessionManager(db)
            captcha_solver = CaptchaSolver(self.settings)
            await captcha_solver.initialize()  # Initialize OCR model
            otp_fetcher = OTPFetcher(self.settings)

            # Create registration workflow
            workflow = RegistrationWorkflow(
                db=db,
                browser_manager=self.browser,
                session_manager=session_manager,
                captcha_solver=captcha_solver,
                otp_fetcher=otp_fetcher,
            )

            # Execute workflow with existing consumer (consumer already created by API)
            result = await workflow.execute_with_consumer(consumer_id=consumer_id)

            self.log.info(
                f"Registration completed for consumer {consumer_id}: {result['bills_downloaded']} bills downloaded",
                extra={
                    "job_id": str(job_id),
                    "consumer_id": str(consumer_id),
                    "bills_downloaded": result["bills_downloaded"],
                },
            )

            # Update job progress
            await self.queue.update_progress(
                job_id=job_id,
                bills_completed=result.get("bill_dates", []),
                bills_pending=[],
            )

    async def process_sync(self, job: dict) -> None:
        """
        Execute sync workflow using SyncWorkflow.
        This handles session restoration, login if needed, and downloading the latest bill.
        """
        job_id = job["id"]
        consumer_id = job["consumer_id"]

        self.log.info(
            f"Starting sync for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # Get database session
        async with self.db_manager.get_session() as db:
            # Initialize workflow dependencies
            from src.automation.session_manager import SessionManager
            from src.automation.captcha import CaptchaSolver
            from src.automation.otp import OTPFetcher

            session_manager = SessionManager(db)
            captcha_solver = CaptchaSolver(self.settings)
            await captcha_solver.initialize()  # Initialize OCR model
            otp_fetcher = OTPFetcher(self.settings)

            # Create sync workflow
            workflow = SyncWorkflow(
                db=db,
                browser_manager=self.browser,
                session_manager=session_manager,
                captcha_solver=captcha_solver,
                otp_fetcher=otp_fetcher,
            )

            # Execute workflow - it handles session restoration, login, and bill sync
            result = await workflow.execute(consumer_id=consumer_id)

            self.log.info(
                f"Sync completed for consumer {consumer_id}: {result['bill_downloaded']}",
                extra={
                    "job_id": str(job_id),
                    "consumer_id": str(consumer_id),
                    "bill_downloaded": result.get("bill_downloaded", False),
                    "bill_date": result.get("bill_date"),
                },
            )

            # Update job progress
            bill_dates = [result["bill_date"]] if result.get("bill_downloaded") else []
            await self.queue.update_progress(
                job_id=job_id,
                bills_completed=bill_dates,
                bills_pending=[],
            )

    def classify_error(self, error: Exception) -> tuple[str, str, bool]:
        """
        Classify error into (type, code, is_permanent).
        Returns: (error_type, error_code, permanent)

        Mappings:
        - CaptchaError -> ('transient', 'CAPTCHA_FAILED', False)
        - OTPError -> ('transient', 'OTP_FAILED', False)
        - SessionExpiredError -> ('session', 'SESSION_EXPIRED', False)
        - CredentialError -> ('credential', 'INVALID_CREDENTIALS', True)
        - PortalError -> ('portal', 'PORTAL_ERROR', False)
        - TimeoutError -> ('transient', 'TIMEOUT', False)
        - Exception -> ('system', 'UNKNOWN', False)
        """
        error_class_name = error.__class__.__name__

        # CAPTCHA errors (check message first to catch LoginException with CAPTCHA message)
        if (
            isinstance(error, CAPTCHAException)
            or "CAPTCHA" in error_class_name
            or "captcha" in str(error).lower()
        ):
            return (ErrorType.TRANSIENT.value, "CAPTCHA_FAILED", False)

        # OTP errors (check for OTP in name or message)
        if "OTP" in error_class_name or "otp" in str(error).lower():
            return (ErrorType.TRANSIENT.value, "OTP_FAILED", False)

        # Session errors
        if "Session" in error_class_name or "session" in str(error).lower():
            if "expired" in str(error).lower():
                return (ErrorType.SESSION.value, "SESSION_EXPIRED", False)
            return (ErrorType.SESSION.value, "SESSION_ERROR", False)

        # Credential errors (only if not already caught by CAPTCHA/OTP checks above)
        if isinstance(error, LoginException) or "Credential" in error_class_name:
            if "invalid" in str(error).lower() or "wrong" in str(error).lower():
                return (ErrorType.CREDENTIAL.value, "INVALID_CREDENTIALS", True)
            return (ErrorType.CREDENTIAL.value, "CREDENTIAL_ERROR", True)

        # Portal errors
        if "Portal" in error_class_name or "portal" in str(error).lower():
            return (ErrorType.PORTAL.value, "PORTAL_ERROR", False)

        # Timeout errors
        if isinstance(error, TimeoutError) or "Timeout" in error_class_name:
            return (ErrorType.TRANSIENT.value, "TIMEOUT", False)

        # Storage errors
        if isinstance(error, StorageException):
            return (ErrorType.SYSTEM.value, "STORAGE_ERROR", False)

        # Browser automation errors (usually transient)
        if isinstance(error, BrowserAutomationException):
            return (ErrorType.TRANSIENT.value, "BROWSER_ERROR", False)

        # Consumer not found (permanent)
        if isinstance(error, ConsumerNotFoundError):
            return (ErrorType.SYSTEM.value, "CONSUMER_NOT_FOUND", True)

        # Default: system error, not permanent
        return (ErrorType.SYSTEM.value, "UNKNOWN", False)
