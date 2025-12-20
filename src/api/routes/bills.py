"""Bill management endpoints"""

import io
import zipfile
from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import (
    get_bill_service,
    get_current_consumer,
    get_db,
    get_storage,
)
from src.core.logging import get_logger
from src.core.rate_limit import RateLimits, limiter
from src.schemas.bill import BillResponse
from src.schemas.common import PaginatedResponse
from src.schemas.consumer import ConsumerResponse
from src.services.bill import BillService
from src.services.storage import StorageClient
from src.utils.exceptions import BillNotFoundError

logger = get_logger(__name__)

router = APIRouter(prefix="/bills", tags=["Bills"])


@router.get("", response_model=PaginatedResponse[BillResponse])
@limiter.limit(RateLimits.READ_DEFAULT)
async def list_bills(
    request: Request,
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    per_page: int = Query(
        20, ge=1, le=100, description="Number of items per page (1-100)"
    ),
    consumer: ConsumerResponse = Depends(get_current_consumer),
    service: BillService = Depends(get_bill_service),
):
    """List bills for current consumer"""
    try:
        skip = (page - 1) * per_page
        bills, total = await service.list_bills_by_consumer(
            consumer_id=consumer.id,
            skip=skip,
            limit=per_page,
        )

        # Convert bills to response models
        bill_responses = []
        for bill in bills:
            # Extract bill_month from bill_date (first day of month)
            bill_month = None
            if bill.bill_date:
                if isinstance(bill.bill_date, datetime):
                    bill_month = bill.bill_date.replace(day=1).date()
                else:
                    # If it's already a date, just set day to 1
                    bill_month = (
                        bill.bill_date.replace(day=1)
                        if hasattr(bill.bill_date, "replace")
                        else bill.bill_date
                    )

            bill_responses.append(
                BillResponse(
                    id=bill.id,
                    bill_month=bill_month,
                    bill_number=bill.bill_number,
                    amount=bill.total_amount,
                    due_date=bill.due_date.date() if bill.due_date else None,
                    download_url=bill.pdf_url or "",
                    downloaded_at=bill.created_at,
                )
            )

        return PaginatedResponse(
            items=bill_responses,
            total=total,
            page=page,
            per_page=per_page,
        )

    except Exception as e:
        logger.error(f"Failed to list bills: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve bills",
        )


@router.get("/{bill_id}", response_model=BillResponse)
@limiter.limit(RateLimits.READ_DEFAULT)
async def get_bill(
    request: Request,
    bill_id: UUID,
    consumer: ConsumerResponse = Depends(get_current_consumer),
    service: BillService = Depends(get_bill_service),
):
    """
    Get bill details with download URL.
    Validates bill belongs to current consumer.
    """
    try:
        bill = await service.get_bill_by_id(bill_id)

        # Validate bill belongs to consumer
        if bill.consumer_id != consumer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bill does not belong to current consumer",
            )

        # Extract bill_month from bill_date (first day of month)
        bill_month = None
        if bill.bill_date:
            if isinstance(bill.bill_date, datetime):
                bill_month = bill.bill_date.replace(day=1).date()
            else:
                # If it's already a date, just set day to 1
                bill_month = (
                    bill.bill_date.replace(day=1)
                    if hasattr(bill.bill_date, "replace")
                    else bill.bill_date
                )

        return BillResponse(
            id=bill.id,
            bill_month=bill_month,
            bill_number=bill.bill_number,
            amount=bill.total_amount,
            due_date=bill.due_date.date() if bill.due_date else None,
            download_url=bill.pdf_url or "",
            downloaded_at=bill.created_at,
        )

    except BillNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bill {bill_id} not found",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get bill: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve bill",
        )


@router.get("/{bill_id}/download")
@limiter.limit(RateLimits.READ_HEAVY)
async def download_bill(
    request: Request,
    bill_id: UUID,
    consumer: ConsumerResponse = Depends(get_current_consumer),
    service: BillService = Depends(get_bill_service),
    storage: StorageClient = Depends(get_storage),
):
    """
    Redirect to presigned download URL.
    Return: RedirectResponse to R2 presigned URL
    """
    try:
        bill = await service.get_bill_by_id(bill_id)

        # Validate bill belongs to consumer
        if bill.consumer_id != consumer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bill does not belong to current consumer",
            )

        # Get presigned URL
        # Extract file key from pdf_url
        file_key = bill.pdf_url

        if not file_key:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bill PDF not available",
            )

        # Extract key from URL if it's a full URL
        if file_key.startswith("http"):
            # Extract key from URL (e.g., https://.../bills/.../file.pdf)
            # Remove the base URL to get just the key
            parts = file_key.split("/")
            try:
                key_index = parts.index("bills")
                file_key = "/".join(parts[key_index:])
            except ValueError:
                # If "bills" not in path, try to extract from end
                # Assume format: .../bills/{consumer_id}/{filename}
                if "bills" in file_key.lower():
                    # Find bills in the path (case insensitive)
                    for i, part in enumerate(parts):
                        if "bills" in part.lower():
                            file_key = "/".join(parts[i:])
                            break
                    else:
                        raise HTTPException(
                            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Invalid bill storage URL format",
                        )
                else:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail="Invalid bill storage URL format",
                    )

        # Generate presigned URL
        presigned_url = await storage.get_presigned_url(file_key)

        if not presigned_url:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to generate download URL",
            )

        return RedirectResponse(url=presigned_url)

    except BillNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bill {bill_id} not found",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to generate download URL: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate download URL",
        )


@router.get("/export/csv")
@limiter.limit(RateLimits.EXPORT)
async def export_bills_csv(
    request: Request,
    from_date: Optional[datetime] = Query(
        None, description="Filter by bill date >= from_date"
    ),
    to_date: Optional[datetime] = Query(
        None, description="Filter by bill date <= to_date"
    ),
    limit: int = Query(10000, ge=1, le=50000, description="Maximum records to export"),
    db: AsyncSession = Depends(get_db),
):
    """
    Export parsed bill data to CSV.

    Downloads a CSV file containing all 218 parsed fields for bills matching
    the specified filters. Each row represents one parsed bill.

    Query Parameters:
    - consumer_no: Filter by consumer number (optional)
    - from_date: Filter bills from this date (optional)
    - to_date: Filter bills up to this date (optional)
    - limit: Maximum records to export (default 10000, max 50000)

    Returns:
    - CSV file download with all parsed bill fields
    """
    try:
        from src.services.csv_export import CSVExportService

        export_service = CSVExportService(db)

        # Generate CSV
        csv_content = await export_service.export_bills_csv(
            consumer_no=consumer_no,
            from_date=from_date,
            to_date=to_date,
            limit=limit,
        )

        # Generate filename
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        if consumer_no:
            filename = f"bills_{consumer_no}_{timestamp}.csv"
        else:
            filename = f"bills_export_{timestamp}.csv"

        # Return as streaming response
        return StreamingResponse(
            io.StringIO(csv_content),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    except Exception as e:
        logger.error(f"Failed to export bills to CSV: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to export bills to CSV",
        )


@router.get("/export/stats")
@limiter.limit(RateLimits.READ_DEFAULT)
async def get_export_stats(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Get statistics about available export data.

    Returns counts of parsed bills by validation status and
    information about the export schema.
    """
    try:
        from src.services.csv_export import CSVExportService

        export_service = CSVExportService(db)
        stats = await export_service.get_export_stats()

        return stats

    except Exception as e:
        logger.error(f"Failed to get export stats: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get export statistics",
        )


@router.get("/export/pdfs")
@limiter.limit(RateLimits.EXPORT)
async def export_bills_pdfs(
    request: Request,
    consumer_no: str = Query(..., description="Consumer number (required)"),
    year: Optional[int] = Query(None, description="Filter by year (e.g., 2025)"),
    db: AsyncSession = Depends(get_db),
):
    """
    Download all bill PDFs for a consumer as a ZIP file.

    Query Parameters:
    - consumer_no: Consumer number (required)
    - year: Filter by year (optional, e.g., 2025)

    Returns:
    - ZIP file containing all matching bill PDFs
    """
    try:
        from src.repositories.bill_repository import BillRepository
        from src.repositories.consumer_repository import ConsumerRepository
        from src.storage.supabase_client import SupabaseStorageClient

        # Find consumer
        consumer_repo = ConsumerRepository(db)
        consumer = await consumer_repo.get_by_consumer_number(consumer_no)
        if not consumer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Consumer {consumer_no} not found",
            )

        # Get bills for consumer
        bill_repo = BillRepository(db)
        bills = await bill_repo.get_all_for_consumer(consumer.id, limit=1000)

        # Filter by year if specified
        if year:
            bills = [b for b in bills if b.bill_date and b.bill_date.year == year]

        if not bills:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No bills found for consumer {consumer_no}"
                + (f" in year {year}" if year else ""),
            )

        # Initialize Supabase storage client
        storage = SupabaseStorageClient()

        # Create ZIP file in memory
        zip_buffer = io.BytesIO()
        downloaded_count = 0
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            for bill in bills:
                if not bill.pdf_url:
                    continue

                try:
                    # Extract storage path from pdf_url
                    # pdf_url is stored as the storage path (e.g., "uuid/2024-01.pdf")
                    storage_path = bill.pdf_url

                    # Download PDF from storage
                    pdf_content = await storage.download_file(storage_path)
                    if pdf_content:
                        # Create filename: YYYY-MM.pdf
                        if bill.bill_date:
                            filename = f"{bill.bill_date.strftime('%Y-%m')}.pdf"
                        else:
                            filename = f"bill_{bill.id}.pdf"
                        zip_file.writestr(filename, pdf_content)
                        downloaded_count += 1
                except Exception as e:
                    logger.warning(f"Failed to download bill {bill.id}: {e}")
                    continue

        if downloaded_count == 0:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No bill PDFs could be downloaded",
            )

        zip_buffer.seek(0)
        zip_bytes = zip_buffer.getvalue()

        # Generate filename
        if year:
            filename = f"bills_{consumer_no}_{year}.zip"
        else:
            filename = f"bills_{consumer_no}_all.zip"

        logger.info(f"Exported {downloaded_count} bill PDFs for consumer {consumer_no}")

        return StreamingResponse(
            io.BytesIO(zip_bytes),
            media_type="application/octet-stream",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "application/zip",
                "Content-Length": str(len(zip_bytes)),
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to export bill PDFs: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to export bill PDFs",
        )


@router.get("/{bill_id}/parsed")
@limiter.limit(RateLimits.READ_DEFAULT)
async def get_parsed_bill_data(
    request: Request,
    bill_id: UUID,
    consumer: ConsumerResponse = Depends(get_current_consumer),
    service: BillService = Depends(get_bill_service),
    db: AsyncSession = Depends(get_db),
):
    """
    Get parsed data for a specific bill.

    Returns the 218 extracted fields from the bill PDF
    along with validation status and confidence score.
    """
    try:
        from src.repositories.parsed_data_repository import ParsedDataRepository

        # Verify bill belongs to consumer
        bill = await service.get_bill_by_id(bill_id)
        if bill.consumer_id != consumer.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bill does not belong to current consumer",
            )

        # Get parsed data
        parsed_repo = ParsedDataRepository(db)
        parsed_data = await parsed_repo.get_by_bill_id(bill_id)

        if not parsed_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Parsed data not found for this bill",
            )

        # Convert to dict
        return parsed_data.to_dict()

    except BillNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Bill {bill_id} not found",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get parsed bill data: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve parsed bill data",
        )
