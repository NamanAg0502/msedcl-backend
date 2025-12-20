"""Job processor for executing automation workflows"""

import traceback
from typing import Optional
from uuid import UUID

from src.automation.browser import BrowserManager
from src.core.config import Settings
from src.core.database import DatabaseManager
from src.core.logging import get_logger
from src.models.enums import ErrorType, JobType
from src.utils.exceptions import (
    ConsumerNotFoundError,
    MSEDCLException,
)
from src.worker.queue import JobQueue
from src.workflows.registration import RegistrationWorkflow
from src.workflows.sync import SyncWorkflow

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
            elif job_type == JobType.PARSING.value:
                await self.process_parsing(job)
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

        Database best practices:
        - Uses transaction with automatic rollback on failure
        - Commits only on successful completion
        - Updates consumer status to FAILED on error
        """
        job_id = job["id"]
        consumer_id = job["consumer_id"]

        self.log.info(
            f"Starting registration for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # Get database session with transaction management
        async with self.db_manager.get_session() as db:
            try:
                # Get consumer by ID to retrieve consumer_number
                from src.repositories.consumer_repository import ConsumerRepository

                consumer_repo = ConsumerRepository(db)
                consumer = await consumer_repo.get_by_id(consumer_id)

                if not consumer:
                    raise ConsumerNotFoundError(f"Consumer {consumer_id} not found")

                consumer_number = consumer.msedcl_consumer_id

                # Initialize workflow dependencies
                from src.automation.captcha import CaptchaSolver
                from src.automation.otp_service import OTPService

                captcha_solver = CaptchaSolver(self.settings)
                await captcha_solver.initialize()  # Initialize OCR model
                otp_service = OTPService(self.settings)

                # Create registration workflow
                workflow = RegistrationWorkflow(
                    db=db,
                    browser_manager=self.browser,
                    captcha_solver=captcha_solver,
                    otp_service=otp_service,
                    job_id=job_id,
                    queue=self.queue,
                )

                # Execute workflow with existing consumer (consumer already created by API)
                result = await workflow.execute_with_consumer(consumer_id=consumer_id)

                # Commit transaction on success
                await db.commit()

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

            except Exception as e:
                # Rollback any pending changes
                await db.rollback()
                self.log.error(
                    f"Registration failed, transaction rolled back",
                    extra={
                        "job_id": str(job_id),
                        "consumer_id": str(consumer_id),
                        "error": str(e),
                    },
                )

                # Update consumer status to FAILED (in new transaction)
                try:
                    async with self.db_manager.get_session() as fail_db:
                        from src.models.enums import ConsumerStatus
                        from src.repositories.consumer_repository import (
                            ConsumerRepository,
                        )

                        fail_repo = ConsumerRepository(fail_db)
                        await fail_repo.update(
                            consumer_id,
                            {
                                "status": ConsumerStatus.FAILED,
                                "failure_reason": str(e)[:500],
                            },
                        )
                        await fail_db.commit()
                except Exception as update_err:
                    self.log.warning(
                        f"Failed to update consumer status to FAILED: {update_err}"
                    )

                raise

    async def process_sync(self, job: dict) -> None:
        """
        Execute sync workflow using SyncWorkflow.
        This handles session restoration, login if needed, and downloading the latest bill.

        Database best practices:
        - Uses transaction with automatic rollback on failure
        - Commits only on successful completion
        """
        job_id = job["id"]
        consumer_id = job["consumer_id"]

        self.log.info(
            f"Starting sync for consumer {consumer_id}",
            extra={"job_id": str(job_id), "consumer_id": str(consumer_id)},
        )

        # Get database session with transaction management
        async with self.db_manager.get_session() as db:
            try:
                # Initialize workflow dependencies
                from src.automation.captcha import CaptchaSolver
                from src.automation.otp_service import OTPService

                captcha_solver = CaptchaSolver(self.settings)
                await captcha_solver.initialize()  # Initialize OCR model
                otp_service = OTPService(self.settings)

                # Create sync workflow
                workflow = SyncWorkflow(
                    db=db,
                    browser_manager=self.browser,
                    captcha_solver=captcha_solver,
                    otp_service=otp_service,
                    job_id=job_id,
                    queue=self.queue,
                )

                # Execute workflow - it handles session restoration, login, and bill sync
                result = await workflow.execute(consumer_id=consumer_id)

                # Commit transaction on success
                await db.commit()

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
                bill_dates = (
                    [result["bill_date"]] if result.get("bill_downloaded") else []
                )
                await self.queue.update_progress(
                    job_id=job_id,
                    bills_completed=bill_dates,
                    bills_pending=[],
                )

            except Exception as e:
                # Rollback any pending changes
                await db.rollback()
                self.log.error(
                    f"Sync failed, transaction rolled back",
                    extra={
                        "job_id": str(job_id),
                        "consumer_id": str(consumer_id),
                        "error": str(e),
                    },
                )
                raise

    async def process_parsing(self, job: dict) -> None:
        """
        Execute parsing workflow for a bill.
        This handles PDF extraction using pdfplumber, field mapping,
        validation, and data storage.

        Runs inline in the main worker (no separate parser worker needed).
        """
        job_id = job["id"]
        consumer_id = job["consumer_id"]
        bill_id = job["bill_id"]

        self.log.info(
            f"Starting parsing for bill {bill_id}",
            extra={
                "job_id": str(job_id),
                "consumer_id": str(consumer_id),
                "bill_id": str(bill_id),
            },
        )

        # Get database session
        async with self.db_manager.get_session() as db:
            from src.models.enums import ParsingStatus
            from src.parser.service import ParserService
            from src.repositories.bill_repository import BillRepository
            from src.repositories.consumer_repository import ConsumerRepository
            from src.repositories.parsed_data_repository import ParsedDataRepository
            from src.repositories.storage_repository import get_storage_repository

            bill_repo = BillRepository(db)
            consumer_repo = ConsumerRepository(db)
            parsed_data_repo = ParsedDataRepository(db)
            storage_repo = get_storage_repository()

            # Get bill record
            bill = await bill_repo.get_by_id(bill_id)
            if not bill:
                raise ValueError(f"Bill {bill_id} not found")

            # Get consumer for consumer_no
            consumer = await consumer_repo.get_by_id(consumer_id)
            if not consumer:
                raise ConsumerNotFoundError(f"Consumer {consumer_id} not found")

            # Check if already parsed
            if await parsed_data_repo.exists(bill_id):
                self.log.info(
                    f"Bill {bill_id} already parsed, skipping",
                    extra={"job_id": str(job_id), "bill_id": str(bill_id)},
                )
                return

            # Update bill status to processing
            await bill_repo.update(
                bill_id, {"parsing_status": ParsingStatus.PROCESSING.value}
            )

            try:
                # Download PDF from storage
                self.log.info(f"Downloading PDF from {bill.storage_path}")
                pdf_bytes = await storage_repo.download_bill_pdf(bill.storage_path)

                # Initialize parser service
                parser_service = ParserService()
                await parser_service.initialize()

                try:
                    # Parse the PDF
                    fields, validation_result = await parser_service.parse_pdf_bytes(
                        pdf_bytes=pdf_bytes,
                        bill_id=bill_id,
                        consumer_no=consumer.msedcl_consumer_id,
                    )

                    # Prepare data for storage
                    storage_data = parser_service.prepare_for_storage(
                        fields, validation_result
                    )

                    # Create parsed data record
                    parsed_data = await parsed_data_repo.create(storage_data)

                    # Update bill parsing status
                    await bill_repo.update(
                        bill_id, {"parsing_status": ParsingStatus.COMPLETED.value}
                    )

                    self.log.info(
                        f"Parsing completed for bill {bill_id}",
                        extra={
                            "job_id": str(job_id),
                            "bill_id": str(bill_id),
                            "parsed_id": str(parsed_data.id),
                            "validation_status": validation_result.status,
                            "confidence": validation_result.confidence_score,
                        },
                    )

                finally:
                    await parser_service.cleanup()

            except Exception as e:
                # Update bill status to failed
                await bill_repo.update(
                    bill_id, {"parsing_status": ParsingStatus.FAILED.value}
                )
                raise

    def classify_error(self, error: Exception) -> tuple[str, str, bool]:
        """
        Classify error into (type, code, is_permanent).
        Returns: (error_type, error_code, permanent)

        Uses exception class properties for classification instead of
        fragile string matching. All MSEDCL exceptions define:
        - error_type: Category (transient, session, credential, portal, system)
        - error_code: Unique error code
        - is_permanent: Whether to retry
        """
        # Use exception properties if it's an MSEDCLException
        if isinstance(error, MSEDCLException):
            return (error.error_type, error.error_code, error.is_permanent)

        # Handle Python built-in TimeoutError
        if isinstance(error, TimeoutError):
            return (ErrorType.TRANSIENT.value, "TIMEOUT", False)

        # Default: system error, not permanent (allows retry)
        return (ErrorType.SYSTEM.value, "UNKNOWN", False)
