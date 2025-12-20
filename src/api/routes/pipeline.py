"""Unified Pipeline API for complete bill processing.

Single endpoint that orchestrates the full workflow:
Consumer Number → Register → Download Bills → Parse → Export CSV → Download Link

Follows repository pattern with clean separation of concerns.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID
import io

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_db
from src.core.logging import get_logger
from src.services.pipeline import PipelineService
from src.schemas.pipeline import (
    ProcessBillsRequest,
    ProcessBillsResponse,
    PipelineStatus,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/pipeline", tags=["Pipeline"])


@router.post(
    "/process",
    response_model=ProcessBillsResponse,
    status_code=status.HTTP_200_OK,
    summary="Process bills for consumer",
    description="""
    Complete bill processing pipeline in a single call:

    1. **Register** - Creates consumer if new, triggers registration job
    2. **Download** - Worker downloads all bills from MSEDCL portal
    3. **Parse** - Extracts 180+ fields from each bill PDF
    4. **Export** - Generates CSV and uploads to storage
    5. **Response** - Returns download URL for CSV

    This endpoint is idempotent - safe to call multiple times.
    For new consumers, returns job_id to poll for completion.
    For existing consumers with bills, parses and returns CSV immediately.
    """,
)
async def process_bills(
    request: ProcessBillsRequest,
    db: AsyncSession = Depends(get_db),
) -> ProcessBillsResponse:
    """
    Process bills for a consumer - complete pipeline.

    Args:
        request: Consumer number and processing options
        db: Database session

    Returns:
        ProcessBillsResponse with status and CSV download URL
    """
    logger.info(f"Pipeline process request: {request.consumer_number}")

    service = PipelineService(db)

    try:
        result = await service.process(
            consumer_number=request.consumer_number,
            force_reparse=request.force_reparse,
        )
        return result

    except Exception as e:
        logger.error(f"Pipeline failed: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Pipeline failed: {str(e)}",
        )


@router.get(
    "/status/{consumer_number}",
    response_model=ProcessBillsResponse,
    summary="Get pipeline status",
    description="Check current status for a consumer without triggering new processing",
)
async def get_status(
    consumer_number: str,
    db: AsyncSession = Depends(get_db),
) -> ProcessBillsResponse:
    """Get current pipeline status for a consumer."""
    logger.info(f"Pipeline status request: {consumer_number}")

    service = PipelineService(db)

    try:
        result = await service.get_status(consumer_number)
        return result

    except Exception as e:
        logger.error(f"Status check failed: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Status check failed: {str(e)}",
        )


@router.get(
    "/download/{consumer_number}",
    summary="Download CSV",
    description="Download parsed bill data as CSV file",
)
async def download_csv(
    consumer_number: str,
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Download CSV directly without storage upload."""
    logger.info(f"CSV download request: {consumer_number}")

    service = PipelineService(db)

    try:
        csv_content, filename = await service.generate_csv(consumer_number)

        return StreamingResponse(
            io.StringIO(csv_content),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"CSV download failed: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Download failed: {str(e)}",
        )
