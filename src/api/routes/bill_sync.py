"""
Bill sync API routes for end-to-end login and bill download.
"""

from fastapi import APIRouter, HTTPException, status, Depends
from pydantic import BaseModel, Field
from uuid import UUID
import structlog

from src.api.deps import get_bill_sync_service
from src.services.bill_sync import BillSyncService
from src.utils.exceptions import (
    LoginException,
    BillDownloadException,
    ConsumerNotFoundError,
)

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/bill-sync", tags=["bill-sync"])


class BillSyncRequest(BaseModel):
    """Request model for bill sync operation."""

    consumer_id: UUID = Field(..., description="UUID of the consumer")
    mobile_number: str = Field(
        ...,
        description="Mobile number for OTP verification (10 digits)",
        min_length=10,
        max_length=10,
    )


class BillSyncResponse(BaseModel):
    """Response model for bill sync operation."""

    success: bool
    message: str
    storage_path: str | None = None
    bill_count: int | None = None
    consumer_number: str | None = None


@router.post(
    "/sync",
    response_model=BillSyncResponse,
    status_code=status.HTTP_200_OK,
    summary="Sync bills for a consumer",
    description="Performs end-to-end login and bill download for a consumer",
    deprecated=True,
)
async def sync_bills(
    request: BillSyncRequest,
    service: BillSyncService = Depends(get_bill_sync_service),
) -> BillSyncResponse:
    """
    Sync bills for a consumer by logging in and downloading bills.

    ⚠️ DEPRECATED: This endpoint executes sync synchronously and will be removed.
    Use POST /jobs/sync instead to create a sync job.

    This endpoint:
    1. Retrieves consumer details from the database
    2. Performs MSEDCL login with OTP verification
    3. Downloads bill history HTML
    4. Uploads to Supabase storage
    5. Returns the storage path and metadata

    Args:
        request: Bill sync request with consumer_id and mobile_number
        service: Bill sync service (injected)

    Returns:
        BillSyncResponse with storage path and metadata

    Raises:
        HTTPException: If consumer not found, login fails, or download fails
    """
    log = logger.bind(
        consumer_id=request.consumer_id,
        mobile_number=request.mobile_number,
    )
    log.warning("DEPRECATED: /bill-sync/sync endpoint called. Use /jobs/sync instead.")

    try:
        result = await service.sync_bills_for_consumer(
            consumer_id=request.consumer_id,
            mobile_number=request.mobile_number,
        )

        log.info("Bill sync completed successfully")
        return BillSyncResponse(
            success=True,
            message="Bills synced successfully",
            storage_path=result.get("storage_path"),
            bill_count=result.get("bill_count"),
            consumer_number=result.get("consumer_number"),
        )

    except ConsumerNotFoundError as e:
        log.error("Consumer not found", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    except LoginException as e:
        log.error("Login failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Login failed: {str(e)}",
        )

    except BillDownloadException as e:
        log.error("Bill download failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Bill download failed: {str(e)}",
        )

    except Exception as e:
        log.error("Unexpected error during bill sync", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Bill sync failed: {str(e)}",
        )
