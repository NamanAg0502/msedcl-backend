"""Login endpoints"""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status

from src.api.deps import get_login_service
from src.core.logging import get_logger
from src.schemas.login import LoginRequest, LoginResponse
from src.services.login import LoginService
from src.utils.exceptions import (
    LoginException,
    ConsumerNotFoundError,
    BrowserAutomationException,
    OTPError,
    ValidationError,
    CAPTCHAException,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/login", tags=["Login"])


@router.post("", response_model=LoginResponse)
async def login(
    request: LoginRequest,
    login_service: LoginService = Depends(get_login_service),
) -> LoginResponse:
    """Login endpoint for MSEDCL portal.

    Executes complete login workflow:
    1. Validates consumer exists
    2. Checks account lock status
    3. Navigates to login page
    4. Fills credentials
    5. Solves CAPTCHA with retries
    6. Generates and validates OTP
    7. Fetches OTP from email
    8. Submits login
    9. Saves session

    Args:
        request: Login request with credentials
        login_service: Login service dependency

    Returns:
        Login response with success status and session ID

    Raises:
        HTTPException: For various error conditions
    """
    logger.info(f"Login API called for login_name: {request.login_name}")

    try:
        result = await login_service.login(
            login_name=request.login_name,
            password=request.password,
        )

        return LoginResponse(
            success=result["success"],
            message=result["message"],
            session_id=result["session_id"],
            timestamp=datetime.now(timezone.utc),
        )

    except ConsumerNotFoundError as e:
        logger.warning(f"Consumer not found: login_name={request.login_name}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    except ValidationError as e:
        logger.warning(
            f"Validation error: login_name={request.login_name}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e),
        )

    except LoginException as e:
        logger.error(f"Login failed: login_name={request.login_name}, error={str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

    except CAPTCHAException as e:
        logger.error(
            f"CAPTCHA solving failed: login_name={request.login_name}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"CAPTCHA solving failed: {str(e)}",
        )

    except OTPError as e:
        logger.error(
            f"OTP fetch failed: login_name={request.login_name}, error={str(e)}"
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OTP fetch failed: {str(e)}",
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
            f"Unexpected error in login endpoint: login_name={request.login_name}, error={str(e)}",
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error",
        )
