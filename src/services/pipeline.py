"""Pipeline Service - Orchestrates existing services for full bill processing.

This service coordinates:
- ConsumerRepository (check/create consumer)
- JobRepository (create registration job)
- BillRepository (get bills)
- ParsedDataRepository (get parsed data)
- ParsingWorkflow (parse bills)
- CSVExportService (generate CSV)
- StorageClient (upload CSV)

No duplicate logic - just orchestration of existing components.
"""

from datetime import datetime
from typing import Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import ConsumerStatus, JobType, ParsingStatus
from src.repositories.consumer_repository import ConsumerRepository
from src.repositories.bill_repository import BillRepository
from src.repositories.job_repository import JobRepository
from src.repositories.parsed_data_repository import ParsedDataRepository
from src.services.csv_export import CSVExportService
from src.storage.supabase_client import SupabaseStorageClient
from src.schemas.pipeline import ProcessBillsResponse, PipelineStatus
from src.workflows.parsing import ParsingWorkflow


class PipelineService:
    """Orchestrates the full bill processing pipeline using existing services."""

    def __init__(
        self,
        db: AsyncSession,
    ):
        self.db = db
        self.log = structlog.get_logger(__name__)

        # Reuse existing repositories
        self.consumer_repo = ConsumerRepository(db)
        self.bill_repo = BillRepository(db)
        self.job_repo = JobRepository(db)
        self.parsed_repo = ParsedDataRepository(db)
        self.csv_service = CSVExportService(db)

        # Use Supabase for CSV storage (already configured)
        self.supabase_storage = SupabaseStorageClient()

    async def process(
        self,
        consumer_number: str,
        force_reparse: bool = False,
    ) -> ProcessBillsResponse:
        """
        Process bills for a consumer - full pipeline.

        Flow:
        1. Check if consumer exists
        2. If not, create consumer + registration job → return job_id
        3. If exists, check bills status
        4. Parse any unparsed bills
        5. Generate CSV and upload to storage
        6. Return download URL

        Args:
            consumer_number: MSEDCL consumer number
            force_reparse: Re-parse even if already parsed

        Returns:
            ProcessBillsResponse with status and CSV URL
        """
        self.log.info("Pipeline process started", consumer_number=consumer_number)

        # Step 1: Check if consumer exists
        consumer = await self.consumer_repo.get_by_consumer_number(consumer_number)

        if not consumer:
            # New consumer - create and queue registration job
            return await self._handle_new_consumer(consumer_number)

        # Step 2: Check consumer status
        if consumer.status == ConsumerStatus.PENDING.value:
            return await self._handle_pending_consumer(consumer)

        if consumer.status == ConsumerStatus.FAILED.value:
            return self._error_response(
                consumer_number,
                consumer.id,
                PipelineStatus.REGISTRATION_FAILED,
                f"Registration failed: {consumer.failure_reason or 'Unknown error'}",
            )

        # Step 3: Get bills
        bills = await self.bill_repo.get_all_for_consumer(consumer.id)

        if not bills:
            return self._error_response(
                consumer_number,
                consumer.id,
                PipelineStatus.NO_BILLS,
                "No bills found. Sync may be in progress.",
            )

        # Step 4: Parse unparsed bills
        bills_parsed, bills_failed, total_fields = await self._parse_bills(
            bills, consumer.msedcl_consumer_id, force_reparse
        )

        # Step 5: Generate and upload CSV
        csv_url, csv_size = await self._export_csv(consumer)

        # Step 6: Build response
        parsed_count = await self._count_parsed_bills(bills)

        return ProcessBillsResponse(
            status=PipelineStatus.COMPLETED,
            message=f"Processed {len(bills)} bills. {parsed_count} parsed successfully.",
            consumer_id=consumer.id,
            consumer_number=consumer_number,
            bills_total=len(bills),
            bills_downloaded=sum(1 for b in bills if b.pdf_url),
            bills_parsed=parsed_count,
            bills_failed=bills_failed,
            csv_download_url=csv_url,
            csv_file_size=csv_size,
            latest_bill_month=self._get_latest_bill_month(bills),
            total_fields_extracted=total_fields,
            timestamp=datetime.utcnow(),
        )

    async def get_status(self, consumer_number: str) -> ProcessBillsResponse:
        """Get current pipeline status without processing."""
        consumer = await self.consumer_repo.get_by_consumer_number(consumer_number)

        if not consumer:
            return self._error_response(
                consumer_number,
                None,
                PipelineStatus.NEW,
                "Consumer not found. Call /process to register.",
            )

        if consumer.status == ConsumerStatus.PENDING.value:
            return await self._handle_pending_consumer(consumer)

        if consumer.status == ConsumerStatus.FAILED.value:
            return self._error_response(
                consumer_number,
                consumer.id,
                PipelineStatus.REGISTRATION_FAILED,
                f"Registration failed: {consumer.failure_reason}",
            )

        bills = await self.bill_repo.get_all_for_consumer(consumer.id)
        parsed_count = await self._count_parsed_bills(bills)
        pending_count = sum(1 for b in bills if b.pdf_url) - parsed_count

        if pending_count > 0:
            status = PipelineStatus.READY_TO_PARSE
            message = f"{pending_count} bills ready to parse"
        elif parsed_count > 0:
            status = PipelineStatus.COMPLETED
            message = f"All {parsed_count} bills parsed"
        else:
            status = PipelineStatus.NO_BILLS
            message = "No bills available"

        return ProcessBillsResponse(
            status=status,
            message=message,
            consumer_id=consumer.id,
            consumer_number=consumer_number,
            bills_total=len(bills),
            bills_downloaded=sum(1 for b in bills if b.pdf_url),
            bills_parsed=parsed_count,
            latest_bill_month=self._get_latest_bill_month(bills),
            timestamp=datetime.utcnow(),
        )

    async def generate_csv(self, consumer_number: str) -> Tuple[str, str]:
        """Generate CSV content for download.

        Returns:
            Tuple of (csv_content, filename)

        Raises:
            ValueError: If consumer not found or no data
        """
        consumer = await self.consumer_repo.get_by_consumer_number(consumer_number)
        if not consumer:
            raise ValueError(f"Consumer {consumer_number} not found")

        csv_content = await self.csv_service.export_consumer_bills_csv(
            consumer_no=consumer_number,
            limit=1000,
        )

        if not csv_content or csv_content.count("\n") <= 1:
            raise ValueError(f"No parsed data for consumer {consumer_number}")

        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"bills_{consumer_number}_{timestamp}.csv"

        return csv_content, filename

    # =========================================================================
    # Private helper methods
    # =========================================================================

    async def _handle_new_consumer(self, consumer_number: str) -> ProcessBillsResponse:
        """Create new consumer and registration job."""
        from src.utils.login_name import (
            generate_unique_login_name,
            generate_default_password,
            generate_mobile_number,
        )
        from src.core.config import settings

        login_name = await generate_unique_login_name(self.db, consumer_number)
        email = settings.GMAIL_ACCOUNT
        mobile = getattr(settings, "DEFAULT_MOBILE_NUMBER", None) or generate_mobile_number()

        # Create consumer (reuses ConsumerRepository)
        consumer = await self.consumer_repo.create({
            "msedcl_consumer_id": consumer_number,
            "login_name": login_name,
            "password_encrypted": generate_default_password(),
            "email_assigned": email,
            "mobile_number": mobile,
            "status": "pending",
        })

        # Create job (reuses JobRepository)
        job = await self.job_repo.create_job({
            "type": JobType.REGISTRATION.value,
            "consumer_id": consumer.id,
            "status": "pending",
            "priority": 1,
            "attempt": 0,
        })

        await self.db.commit()

        self.log.info(
            "New consumer registered",
            consumer_id=str(consumer.id),
            job_id=str(job["id"]),
        )

        return ProcessBillsResponse(
            status=PipelineStatus.REGISTRATION_PENDING,
            message="Registration job created. Bills will be downloaded automatically.",
            consumer_id=consumer.id,
            consumer_number=consumer_number,
            job_id=job["id"],
            job_status="pending",
            timestamp=datetime.utcnow(),
        )

    async def _handle_pending_consumer(self, consumer) -> ProcessBillsResponse:
        """Handle consumer with pending registration."""
        # Check if there's an active job
        jobs = await self.job_repo.get_jobs_for_consumer(consumer.id)
        active_job = next(
            (j for j in jobs if j["status"] in ("pending", "processing")),
            None,
        )

        return ProcessBillsResponse(
            status=PipelineStatus.REGISTRATION_PENDING,
            message="Registration in progress. Please wait.",
            consumer_id=consumer.id,
            consumer_number=consumer.msedcl_consumer_id,
            job_id=active_job["id"] if active_job else None,
            job_status=active_job["status"] if active_job else None,
            timestamp=datetime.utcnow(),
        )

    async def _parse_bills(
        self,
        bills,
        consumer_no: str,
        force_reparse: bool,
    ) -> Tuple[int, int, int]:
        """Parse unparsed bills using ParsingWorkflow."""
        bills_to_parse = []

        for bill in bills:
            if not bill.pdf_url:
                continue
            if not force_reparse:
                existing = await self.parsed_repo.get_by_bill_id(bill.id)
                if existing:
                    continue
            bills_to_parse.append(bill)

        if not bills_to_parse:
            return 0, 0, 0

        # Use existing ParsingWorkflow
        workflow = ParsingWorkflow(self.db)
        await workflow.initialize()

        parsed = 0
        failed = 0
        total_fields = 0

        try:
            for bill in bills_to_parse:
                try:
                    result = await workflow.execute(
                        bill_id=bill.id,
                        consumer_no=consumer_no,
                        force_reparse=force_reparse,
                    )
                    parsed += 1
                    total_fields += result.get("fields_extracted", 0)
                except Exception as e:
                    self.log.error(f"Failed to parse bill {bill.id}: {e}")
                    failed += 1

            await self.db.commit()
        finally:
            await workflow.cleanup()

        return parsed, failed, total_fields

    async def _export_csv(self, consumer) -> Tuple[Optional[str], Optional[int]]:
        """Generate CSV and upload to Supabase storage."""
        try:
            csv_content = await self.csv_service.export_consumer_bills_csv(
                consumer_no=consumer.msedcl_consumer_id,
                limit=1000,
            )

            if not csv_content:
                return None, None

            csv_bytes = csv_content.encode("utf-8")
            csv_size = len(csv_bytes)

            # Upload to Supabase storage
            timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            filename = f"bills_{consumer.msedcl_consumer_id}_{timestamp}.csv"

            try:
                _, url = await self.supabase_storage.upload_csv(
                    consumer_id=str(consumer.id),
                    filename=filename,
                    csv_content=csv_bytes,
                )
                self.log.info(f"CSV uploaded to Supabase: {url}")
                return url, csv_size
            except Exception as e:
                self.log.warning(f"CSV upload to Supabase failed: {e}")
                # Return None for URL but still return size
                return None, csv_size

        except Exception as e:
            self.log.error(f"CSV export failed: {e}")
            return None, None

    async def _count_parsed_bills(self, bills) -> int:
        """Count how many bills have been parsed."""
        count = 0
        for bill in bills:
            parsed = await self.parsed_repo.get_by_bill_id(bill.id)
            if parsed:
                count += 1
        return count

    def _get_latest_bill_month(self, bills) -> Optional[str]:
        """Get the latest bill month string."""
        if not bills:
            return None
        sorted_bills = sorted(
            [b for b in bills if b.bill_date],
            key=lambda b: b.bill_date,
            reverse=True,
        )
        if sorted_bills:
            return sorted_bills[0].bill_date.strftime("%b-%Y")
        return None

    def _error_response(
        self,
        consumer_number: str,
        consumer_id: Optional[UUID],
        status: PipelineStatus,
        message: str,
    ) -> ProcessBillsResponse:
        """Build error response."""
        return ProcessBillsResponse(
            status=status,
            message=message,
            consumer_id=consumer_id,
            consumer_number=consumer_number,
            timestamp=datetime.utcnow(),
        )
