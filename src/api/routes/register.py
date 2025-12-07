"""Register endpoints"""

from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status

from src.api.deps import get_register_service
from src.core.logging import get_logger
from src.schemas.register import RegisterRequest, RegisterResponse
from src.services.register import RegisterService
from src.utils.exceptions import (
    LoginException,
    DuplicateConsumerError,
    BrowserAutomationException,
    OTPError,
    ValidationError,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/register", tags=["Register"])


@router.post("", response_model=RegisterResponse, deprecated=True)
async def register(
    request: RegisterRequest,
    register_service: RegisterService = Depends(get_register_service),
) -> RegisterResponse:
    """Register endpoint for MSEDCL portal.

    ⚠️ DEPRECATED: This endpoint executes registration synchronously and will be removed.
    Use POST /jobs/registration instead to create a registration job.

    Executes complete registration workflow:
    1. Validates consumer doesn't already exist
    2. Checks login name availability
    3. Navigates to registration page
    4. Fills registration details
    5. Solves CAPTCHA with retries
    6. Generates and validates OTP
    7. Fetches OTP from email
    8. Submits registration
    9. Creates consumer record
    10. Saves session

    Args:
        request: Register request with consumer details
        register_service: Register service dependency

    Returns:
        Register response with success status and consumer ID

    Raises:
        HTTPException: For various error conditions
    """
    logger.warning(
        f"DEPRECATED: /register endpoint called for consumer_number: {request.consumer_number}. "
        f"Use /jobs/registration instead."
    )

    try:
        result = await register_service.register(
            consumer_number=request.consumer_number,
        )

        return RegisterResponse(
            success=result["success"],
            message=result["message"],
            consumer_id=result["consumer_id"],
            timestamp=datetime.utcnow(),
        )

    except DuplicateConsumerError as e:
        logger.warning(
            f"Consumer already exists: consumer_number={request.consumer_number}"
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )

    except ValidationError as e:
        logger.warning(
            f"Validation error: consumer_number={request.consumer_number}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )

    except LoginException as e:
        logger.error(
            f"Registration failed: consumer_number={request.consumer_number}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    except OTPError as e:
        logger.error(
            f"OTP fetch failed: consumer_number={request.consumer_number}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OTP fetch failed: {str(e)}",
        )

    except BrowserAutomationException as e:
        logger.error(
            f"Browser automation error: consumer_number={request.consumer_number}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Browser automation error: {str(e)}",
        )

    except Exception as e:
        logger.error(
            f"Unexpected error in register endpoint: consumer_number={request.consumer_number}, error={str(e)}",
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error",
        )
