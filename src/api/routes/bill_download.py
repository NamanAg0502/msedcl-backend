"""Bill download endpoints"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from src.api.deps import get_bill_download_service, get_login_service, get_session_restoration_service
from src.core.logging import get_logger
from src.services.bill_download import BillDownloadService
from src.services.login import LoginService
from src.services.session_restoration import SessionRestorationService
from src.utils.exceptions import (
    BrowserAutomationException,
    LoginException,
    ConsumerNotFoundError,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/bills", tags=["Bills"])


# Schemas
from pydantic import BaseModel


class BillDownloadRequest(BaseModel):
    """Request to download bills for a consumer"""

    login_name: str
    password: str


class BillDownloadResponse(BaseModel):
    """Response for bill download"""

    success: bool
    message: str
    bills_downloaded: int
    bills_failed: int
    timestamp: datetime


class LatestBillDownloadResponse(BaseModel):
    """Response for latest bill download"""

    success: bool
    message: str
    bill_downloaded: bool
    bill_id: Optional[str]
    timestamp: datetime


@router.post("/download-all", response_model=BillDownloadResponse)
async def download_all_bills(
    request: BillDownloadRequest,
    login_service: LoginService = Depends(get_login_service),
    bill_service: BillDownloadService = Depends(get_bill_download_service),
    restoration_service: SessionRestorationService = Depends(get_session_restoration_service),
) -> BillDownloadResponse:
    """Download all available bills for a consumer.

    This endpoint:
    1. Logs in to MSEDCL portal
    2. Navigates to bills page
    3. Downloads all available bills
    4. Uploads to Supabase Storage
    5. Creates bill records in database

    Args:
        request: Login credentials
        login_service: Login service dependency
        bill_service: Bill download service dependency
        restoration_service: Session restoration service dependency

    Returns:
        Download result with counts

    Raises:
        HTTPException: For various error conditions
    """
    logger.info(f"Download all bills API called for login_name: {request.login_name}")

    context = None
    try:
        # Step 1: Login to get consumer and session
        login_result = await login_service.login(
            login_name=request.login_name,
            password=request.password,
        )

        consumer_id = UUID(login_result["session_id"])

        logger.info(f"Login successful, consumer_id: {consumer_id}")

        # Step 2: Restore authenticated context from saved session
        context = await restoration_service.restore_authenticated_context(consumer_id)
        if not context:
            logger.error(
                f"Failed to restore authenticated context for consumer {consumer_id}"
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to restore authenticated session",
            )

        # Step 3: Create authenticated template
        page = await context.new_page()

        from src.automation.templates.msedcl import MSEDCLTemplate
        template = MSEDCLTemplate(
            page=page,
            consumer={},  # No login needed, already authenticated
            session_manager=None,
            captcha_solver=None,
            otp_fetcher=None,
            log=logger,
        )

        # Step 4: Download all bills
        success_count, failed_count, bill_ids = await bill_service.download_all_bills(
            consumer_id=consumer_id,
            template=template,
            delay_between_downloads_ms=500,
        )

        logger.info(
            f"Bill download completed for consumer {consumer_id}",
            success=success_count,
            failed=failed_count,
            total_bills=len(bill_ids),
        )

        return BillDownloadResponse(
            success=True,
            message=f"Downloaded {success_count} bills successfully",
            bills_downloaded=success_count,
            bills_failed=failed_count,
            timestamp=datetime.utcnow(),
        )

    except ConsumerNotFoundError as e:
        logger.warning(f"Consumer not found: login_name={request.login_name}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    except LoginException as e:
        logger.error(
            f"Login failed: login_name={request.login_name}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    except BrowserAutomationException as e:
        logger.error(
            f"Browser automation error: login_name={request.login_name}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Browser automation error: {str(e)}",
        )

    except Exception as e:
        logger.error(
            f"Unexpected error in download all bills endpoint: login_name={request.login_name}, error={str(e)}",
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error",
        )
    finally:
        # Close context if it was created
        if context:
            try:
                await context.close()
            except Exception as e:
                logger.warning(f"Error closing context: {str(e)}")


@router.post("/download-latest", response_model=LatestBillDownloadResponse)
async def download_latest_bill(
    request: BillDownloadRequest,
    login_service: LoginService = Depends(get_login_service),
    bill_service: BillDownloadService = Depends(get_bill_download_service),
    restoration_service: SessionRestorationService = Depends(get_session_restoration_service),
) -> LatestBillDownloadResponse:
    """Download latest bill for a consumer (incremental sync).

    This endpoint:
    1. Logs in to MSEDCL portal
    2. Checks if new bill is available (based on last_bill_date)
    3. Downloads only the latest bill if new
    4. Uploads to Supabase Storage
    5. Creates bill record in database

    Args:
        request: Login credentials
        login_service: Login service dependency
        bill_service: Bill download service dependency
        restoration_service: Session restoration service dependency

    Returns:
        Download result with bill ID if downloaded

    Raises:
        HTTPException: For various error conditions
    """
    logger.info(f"Download latest bill API called for login_name: {request.login_name}")

    context = None
    try:
        # Step 1: Login to get consumer and session
        login_result = await login_service.login(
            login_name=request.login_name,
            password=request.password,
        )

        consumer_id = UUID(login_result["session_id"])

        logger.info(f"Login successful, consumer_id: {consumer_id}")

        # Step 2: Restore authenticated context from saved session
        context = await restoration_service.restore_authenticated_context(consumer_id)
        if not context:
            logger.error(
                f"Failed to restore authenticated context for consumer {consumer_id}"
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to restore authenticated session",
            )

        # Step 3: Create authenticated template
        page = await context.new_page()

        from src.automation.templates.msedcl import MSEDCLTemplate
        template = MSEDCLTemplate(
            page=page,
            consumer={},  # No login needed, already authenticated
            session_manager=None,
            captcha_solver=None,
            otp_fetcher=None,
            log=logger,
        )

        # Step 4: Download latest bill only
        downloaded, bill_id = await bill_service.download_latest_bill(
            consumer_id=consumer_id,
            template=template,
            delay_between_downloads_ms=500,
        )

        logger.info(
            f"Latest bill download completed for consumer {consumer_id}",
            downloaded=downloaded,
            bill_id=str(bill_id) if bill_id else None,
        )

        return LatestBillDownloadResponse(
            success=True,
            message="Latest bill check completed" if not downloaded else "Latest bill downloaded successfully",
            bill_downloaded=downloaded,
            bill_id=str(bill_id) if bill_id else None,
            timestamp=datetime.utcnow(),
        )

    except ConsumerNotFoundError as e:
        logger.warning(f"Consumer not found: login_name={request.login_name}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    except LoginException as e:
        logger.error(
            f"Login failed: login_name={request.login_name}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    except BrowserAutomationException as e:
        logger.error(
            f"Browser automation error: login_name={request.login_name}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Browser automation error: {str(e)}",
        )

    except Exception as e:
        logger.error(
            f"Unexpected error in download latest bill endpoint: login_name={request.login_name}, error={str(e)}",
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error",
        )
    finally:
        # Close context if it was created
        if context:
            try:
                await context.close()
            except Exception as e:
                logger.warning(f"Error closing context: {str(e)}")
