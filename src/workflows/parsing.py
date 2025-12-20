"""Parsing workflow for bill PDF extraction.

This workflow handles:
1. Download PDF from storage
2. Parse PDF using the appropriate parser (based on bill type)
3. Store parsed data in database
4. Export to CSV and upload to storage
"""

from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from uuid import UUID
import tempfile
import io

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import BillType, ParsingStatus
from src.parser.service import ParserService
from src.repositories.bill_repository import BillRepository
from src.repositories.parsed_data_repository import ParsedDataRepository
from src.repositories.storage_repository import get_storage_repository
from src.workflows.base import BaseWorkflow


class ParsingWorkflow(BaseWorkflow):
    """Workflow for parsing bill PDFs and extracting structured data.

    This workflow:
    1. Downloads PDF from storage
    2. Detects bill type from content
    3. Parses using appropriate parser template
    4. Stores parsed data in database
    5. Optionally exports to CSV
    """

    def __init__(
        self,
        db: AsyncSession,
        parser_service: Optional[ParserService] = None,
    ):
        """Initialize parsing workflow.

        Args:
            db: Database session
            parser_service: Optional parser service (will create if not provided)
        """
        super().__init__()
        self.db = db
        self.bill_repo = BillRepository(db)
        self.parsed_repo = ParsedDataRepository(db)
        self.storage_repo = get_storage_repository()
        self.parser_service = parser_service or ParserService()
        self._initialized = False

    async def initialize(self) -> bool:
        """Initialize the workflow and parser service."""
        if self._initialized:
            return True

        success = await self.parser_service.initialize()
        self._initialized = success
        return success

    async def execute(
        self,
        bill_id: UUID,
        consumer_no: str,
        force_reparse: bool = False,
    ) -> Dict[str, Any]:
        """Execute parsing workflow for a single bill.

        Args:
            bill_id: UUID of the bill to parse
            consumer_no: Consumer number for reference
            force_reparse: If True, re-parse even if already parsed

        Returns:
            Dictionary with parsing results including:
            - success: bool
            - fields_extracted: int
            - validation_status: str
            - confidence: float
            - parsed_data_id: UUID (if stored)

        Raises:
            RuntimeError: If initialization fails or PDF not found
        """
        self._log_workflow_start("Parsing", bill_id=str(bill_id), consumer_no=consumer_no)

        if not self._initialized:
            if not await self.initialize():
                raise RuntimeError("Failed to initialize parsing workflow")

        try:
            # Get bill record
            bill = await self.bill_repo.get_by_id(bill_id)
            if not bill:
                raise RuntimeError(f"Bill {bill_id} not found")

            # Check if already parsed (unless force_reparse)
            if not force_reparse:
                existing = await self.parsed_repo.get_by_bill_id(bill_id)
                if existing:
                    self.log.info(
                        "Bill already parsed, skipping",
                        bill_id=str(bill_id),
                        parsed_id=str(existing.id),
                    )
                    return {
                        "success": True,
                        "already_parsed": True,
                        "parsed_data_id": existing.id,
                        "validation_status": existing.validation_status,
                    }

            # Update bill status to processing
            await self.bill_repo.update(bill_id, {"parsing_status": ParsingStatus.PROCESSING.value})

            # Download PDF from storage
            storage_path = bill.pdf_url
            if not storage_path:
                raise RuntimeError(f"Bill {bill_id} has no PDF URL")

            self.log.info(
                "Downloading bill PDF from storage",
                storage_path=storage_path,
            )

            pdf_bytes = await self.storage_repo.download_bill_pdf(storage_path)
            self.log.info(
                "PDF downloaded successfully",
                size_bytes=len(pdf_bytes),
                storage_path=storage_path,
            )

            # Detect bill type (for future extensibility)
            bill_type = await self._detect_bill_type(pdf_bytes)

            # Parse PDF
            fields, validation_result = await self.parser_service.parse_pdf_bytes(
                pdf_bytes=pdf_bytes,
                bill_id=bill_id,
                consumer_no=consumer_no,
            )

            # Prepare for storage
            storage_data = self.parser_service.prepare_for_storage(fields, validation_result)
            storage_data["bill_id"] = bill_id

            # Delete existing parsed data if re-parsing
            if force_reparse:
                existing = await self.parsed_repo.get_by_bill_id(bill_id)
                if existing:
                    await self.parsed_repo.delete(existing.id)

            # Store parsed data
            parsed_data = await self.parsed_repo.create(storage_data)

            # Update bill status to completed
            await self.bill_repo.update(bill_id, {"parsing_status": ParsingStatus.COMPLETED.value})

            self.log.info(
                "Parsed data stored",
                bill_id=str(bill_id),
                parsed_id=str(parsed_data.id),
                validation_status=validation_result.status,
            )

            self._log_workflow_complete(
                "Parsing",
                bill_id=str(bill_id),
                fields_extracted=len(fields),
                validation_status=validation_result.status,
            )

            return {
                "success": True,
                "already_parsed": False,
                "parsed_data_id": parsed_data.id,
                "fields_extracted": len(fields),
                "validation_status": validation_result.status,
                "confidence": validation_result.confidence_score,
                "bill_type": bill_type.value,
            }

        except Exception as e:
            self._log_workflow_error("Parsing", e, bill_id=str(bill_id))

            # Update bill status to failed
            try:
                await self.bill_repo.update(bill_id, {"parsing_status": ParsingStatus.FAILED.value})
            except Exception:
                pass

            raise

    async def execute_batch(
        self,
        bill_ids: list[UUID],
        consumer_no: str,
        force_reparse: bool = False,
    ) -> Dict[str, Any]:
        """Execute parsing workflow for multiple bills.

        Args:
            bill_ids: List of bill UUIDs to parse
            consumer_no: Consumer number for reference
            force_reparse: If True, re-parse even if already parsed

        Returns:
            Dictionary with batch results including:
            - success_count: int
            - error_count: int
            - results: list of individual results
        """
        self._log_workflow_start(
            "BatchParsing",
            bill_count=len(bill_ids),
            consumer_no=consumer_no,
        )

        if not self._initialized:
            if not await self.initialize():
                raise RuntimeError("Failed to initialize parsing workflow")

        results = []
        success_count = 0
        error_count = 0

        for bill_id in bill_ids:
            try:
                result = await self.execute(
                    bill_id=bill_id,
                    consumer_no=consumer_no,
                    force_reparse=force_reparse,
                )
                results.append({"bill_id": str(bill_id), **result})
                success_count += 1
            except Exception as e:
                results.append({
                    "bill_id": str(bill_id),
                    "success": False,
                    "error": str(e),
                })
                error_count += 1

        self._log_workflow_complete(
            "BatchParsing",
            success_count=success_count,
            error_count=error_count,
        )

        return {
            "success_count": success_count,
            "error_count": error_count,
            "total": len(bill_ids),
            "results": results,
        }

    async def _detect_bill_type(self, pdf_bytes: bytes) -> BillType:
        """Detect the type of bill from PDF content.

        Currently defaults to HT_INDUSTRIAL. Will be extended to
        detect other bill types based on tariff codes.

        Args:
            pdf_bytes: Raw PDF content

        Returns:
            Detected BillType
        """
        # For now, we only support HT Industrial bills
        # Future: Parse first page and detect tariff type
        # Look for patterns like:
        # - "HT-I A" -> HT_INDUSTRIAL
        # - "HT-II" -> HT_COMMERCIAL
        # - "LT-I" -> LT_DOMESTIC
        # etc.

        return BillType.HT_INDUSTRIAL

    async def cleanup(self) -> None:
        """Cleanup resources."""
        if self.parser_service:
            await self.parser_service.cleanup()
        self._initialized = False
