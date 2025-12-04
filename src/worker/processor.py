"""Job processor for executing automation workflows"""

import traceback
from typing import Optional
from uuid import UUID

from src.worker.queue import JobQueue
from src.automation.browser import BrowserAutomation
from src.services.storage import StorageClient
from src.core.config import Settings
from src.core.logging import get_logger
from src.models.enums import JobType, ErrorType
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
        browser_manager: BrowserAutomation,
        storage: StorageClient,
        settings: Settings,
    ):
        self.queue = queue
        self.browser = browser_manager
        self.storage = storage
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
        Execute registration workflow:
        1. Create browser context
        2. Navigate to MSEDCL portal
        3. Perform registration/login
        4. Solve CAPTCHA
        5. Handle OTP
        6. Navigate to bill history
        7. Download all historical bills
        8. Upload to storage
        9. Update consumer status to 'active'
        """
        job_id = job["id"]
        consumer_id = job["consumer_id"]

        self.log.info(
            f"Starting registration for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # TODO: Implement actual registration workflow
        # For now, this is a stub that simulates the process

        # Step 1: Create browser context
        # await self.browser.start()

        # Step 2-9: Registration steps (stubbed)
        # This will be implemented later with actual browser automation

        self.log.info(
            f"Registration completed for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # Simulate progress updates
        await self.queue.update_progress(
            job_id=job_id,
            bills_completed=["2024-01", "2024-02"],  # Example
            bills_pending=[],  # Example
        )

    async def process_sync(self, job: dict) -> None:
        """
        Execute sync workflow:
        1. Load or create session
        2. Validate session
        3. If expired, re-login
        4. Navigate to bill history
        5. Download latest bill
        6. Upload to storage
        7. Update consumer last_sync_at
        """
        job_id = job["id"]
        consumer_id = job["consumer_id"]

        self.log.info(
            f"Starting sync for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # TODO: Implement actual sync workflow
        # For now, this is a stub that simulates the process

        # Step 1-7: Sync steps (stubbed)
        # This will be implemented later with actual browser automation

        self.log.info(
            f"Sync completed for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # Simulate progress updates
        await self.queue.update_progress(
            job_id=job_id,
            bills_completed=["2024-03"],  # Example
            bills_pending=[],  # Example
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

        # CAPTCHA errors
        if isinstance(error, CAPTCHAException) or "CAPTCHA" in error_class_name:
            return (ErrorType.TRANSIENT.value, "CAPTCHA_FAILED", False)

        # OTP errors (check for OTP in name or message)
        if "OTP" in error_class_name or "otp" in str(error).lower():
            return (ErrorType.TRANSIENT.value, "OTP_FAILED", False)

        # Session errors
        if "Session" in error_class_name or "session" in str(error).lower():
            if "expired" in str(error).lower():
                return (ErrorType.SESSION.value, "SESSION_EXPIRED", False)
            return (ErrorType.SESSION.value, "SESSION_ERROR", False)

        # Credential errors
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
