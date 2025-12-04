"""Bill management endpoints"""

from datetime import datetime
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.responses import RedirectResponse

from src.api.deps import (
    get_current_consumer,
    get_bill_service,
    get_storage,
)
from src.schemas.consumer import ConsumerResponse
from src.services.storage import StorageClient
from src.services.bill import BillService
from src.schemas.bill import BillResponse
from src.schemas.common import PaginatedResponse
from src.core.logging import get_logger
from src.utils.exceptions import BillNotFoundError

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/bills", tags=["Bills"])


@router.get("", response_model=PaginatedResponse[BillResponse])
async def list_bills(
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
async def get_bill(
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
async def download_bill(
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
