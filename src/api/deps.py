"""Dependencies for API routes"""

from typing import AsyncGenerator, cast
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from fastapi import Depends, HTTPException, status, Header

from src.core.database import db
from src.core.config import settings
from src.core.logging import get_logger
from src.services.storage import StorageClient
from src.services.consumer import ConsumerService
from src.services.bill import BillService
from src.services.job import JobService
from src.services.login import LoginService
from src.services.register import RegisterService
from src.services.bill_download import BillDownloadService
from src.services.bill_sync import BillSyncService
from src.services.session_restoration import SessionRestorationService
from src.storage.supabase_client import SupabaseStorageClient
from src.schemas.consumer import ConsumerResponse
from src.utils.exceptions import ConsumerNotFoundError

logger = get_logger(__name__)

# Storage client singleton
_storage_client: StorageClient | None = None
_supabase_storage_client: SupabaseStorageClient | None = None

# Browser manager singleton
_browser_manager = None
_captcha_solver = None
_otp_fetcher = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Database session dependency"""
    async with db.get_session() as session:
        yield session


async def get_storage() -> StorageClient:
    """Storage client dependency"""
    global _storage_client
    if _storage_client is None:
        _storage_client = StorageClient()
    return _storage_client


async def get_supabase_storage() -> SupabaseStorageClient:
    """Supabase storage client dependency"""
    global _supabase_storage_client
    if _supabase_storage_client is None:
        _supabase_storage_client = SupabaseStorageClient()
    return _supabase_storage_client


async def get_consumer_service(
    db: AsyncSession = Depends(get_db),
) -> ConsumerService:
    """Consumer service dependency"""
    return ConsumerService(db)


async def get_bill_service(
    db: AsyncSession = Depends(get_db),
    storage: StorageClient = Depends(get_storage),
) -> BillService:
    """Bill service dependency"""
    return BillService(db)


async def get_job_service(
    db: AsyncSession = Depends(get_db),
) -> JobService:
    """Job service dependency"""
    return JobService(db)


async def get_login_service(
    db: AsyncSession = Depends(get_db),
) -> LoginService:
    """Login service dependency with all required components"""
    global _browser_manager, _captcha_solver, _otp_fetcher

    # Initialize browser manager if not already done
    if _browser_manager is None:
        from src.automation.browser import BrowserManager

        _browser_manager = BrowserManager(settings)
        # Start browser manager (idempotent)
        if not _browser_manager.browser:
            await _browser_manager.start()

    # Initialize CAPTCHA solver if not already done
    if _captcha_solver is None:
        from src.automation.captcha import CaptchaSolver

        _captcha_solver = CaptchaSolver(settings)
        await _captcha_solver.initialize()

    # Initialize OTP fetcher if not already done
    if _otp_fetcher is None:
        from src.automation.otp import OTPFetcher

        _otp_fetcher = OTPFetcher(settings)

    # Initialize session manager
    from src.automation.session_manager import SessionManager

    session_manager = SessionManager(db)

    return LoginService(
        db=db,
        browser_manager=_browser_manager,
        session_manager=session_manager,
        captcha_solver=_captcha_solver,
        otp_fetcher=_otp_fetcher,
    )


async def get_register_service(
    db: AsyncSession = Depends(get_db),
) -> RegisterService:
    """Register service dependency with all required components"""
    global _browser_manager, _captcha_solver, _otp_fetcher

    # Initialize browser manager if not already done
    if _browser_manager is None:
        from src.automation.browser import BrowserManager

        _browser_manager = BrowserManager(settings)
        # Start browser manager (idempotent)
        if not _browser_manager.browser:
            await _browser_manager.start()

    # Initialize OTP fetcher if not already done
    if _otp_fetcher is None:
        from src.automation.otp import OTPFetcher

        _otp_fetcher = OTPFetcher(settings)

    # Initialize session manager
    from src.automation.session_manager import SessionManager

    session_manager = SessionManager(db)

    return RegisterService(
        db=db,
        browser_manager=_browser_manager,
        session_manager=session_manager,
        otp_fetcher=_otp_fetcher,
    )


async def get_bill_sync_service(
    db: AsyncSession = Depends(get_db),
) -> BillSyncService:
    """Bill sync service dependency"""
    global _browser_manager, _captcha_solver, _otp_fetcher, _supabase_storage_client

    if _browser_manager is None:
        from src.automation.browser import BrowserManager

        _browser_manager = BrowserManager(settings)
        await _browser_manager.start()

    if _captcha_solver is None:
        from src.automation.captcha import CaptchaSolver

        """Bill sync service dependency"""
        _captcha_solver = CaptchaSolver(settings)
        await _captcha_solver.initialize()

    if _otp_fetcher is None:
        from src.automation.otp import OTPFetcher

        _otp_fetcher = OTPFetcher(settings)

    if _storage_client is None:
        from src.storage.supabase_client import SupabaseStorageClient

        _supabase_storage_client = SupabaseStorageClient()

    # Initialize session manager
    from src.automation.session_manager import SessionManager

    session_manager = SessionManager(db)

    return BillSyncService(
        db=db,
        browser_manager=_browser_manager,
        session_manager=session_manager,
        captcha_solver=_captcha_solver,
        otp_fetcher=_otp_fetcher,
        storage_client=cast(SupabaseStorageClient, _supabase_storage_client),
    )


async def get_bill_download_service(
    db: AsyncSession = Depends(get_db),
    storage_client: SupabaseStorageClient = Depends(get_supabase_storage),
) -> BillDownloadService:
    """Bill download service dependency"""
    return BillDownloadService(
        db=db,
        storage_client=storage_client,
    )


async def get_session_restoration_service(
    db: AsyncSession = Depends(get_db),
) -> SessionRestorationService:
    """Session restoration service dependency"""
    global _browser_manager

    # Initialize browser manager if not already done
    if _browser_manager is None:
        from src.automation.browser import BrowserManager

        _browser_manager = BrowserManager(settings)
        # Start browser manager (idempotent)
        if not _browser_manager.browser:
            await _browser_manager.start()

    # Initialize session manager
    from src.automation.session_manager import SessionManager

    session_manager = SessionManager(db)

    return SessionRestorationService(
        db=db,
        browser_manager=_browser_manager,
        session_manager=session_manager,
    )


async def get_current_user_id(
    authorization: str = Header(..., alias="Authorization"),
) -> UUID:
    """
    Extract and validate user_id from Supabase JWT.
    - Parse Bearer token
    - Decode JWT (verify with Supabase JWT secret)
    - Extract user_id from 'sub' claim
    Raises: HTTPException 401 if invalid
    """
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        # Parse Bearer token
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise ValueError("Invalid authorization format")

        token = parts[1]

        # TODO: In production, decode and verify JWT with Supabase secret
        # For now, mock: expect token to be a UUID (user_id)
        # In production, use: jwt.decode(token, settings.SUPABASE_JWT_SECRET, algorithms=["HS256"])
        # and extract user_id from payload['sub']

        # Mock implementation: token is user_id UUID
        user_id = UUID(token)
        return user_id

    except (ValueError, AttributeError) as e:
        logger.warning(f"Invalid authorization header: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header format. Use 'Bearer <token>'",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except Exception as e:
        logger.error(f"Error validating token: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token validation failed",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_consumer(
    user_id: UUID = Depends(get_current_user_id),
    service: ConsumerService = Depends(get_consumer_service),
) -> ConsumerResponse:
    """
    Get consumer for current user.
    Raises: HTTPException 404 if not registered
    """
    try:
        # Use service method to get consumer by user_id
        consumer = await service.get_consumer_by_user_id(user_id)

        # Convert to response model
        # Map from table schema to response schema
        from src.models.enums import ConsumerStatus

        # Get status from consumer if available, otherwise default
        consumer_status = (
            ConsumerStatus(consumer.status)
            if hasattr(consumer, "status") and consumer.status
            else ConsumerStatus.PENDING
        )

        return ConsumerResponse(
            id=consumer.id,
            msedcl_consumer_id=consumer.msedcl_consumer_id,
            status=consumer_status,
            last_bill_date=consumer.last_bill_date,
            last_sync_at=(
                consumer.last_sync_at if hasattr(consumer, "last_sync_at") else None
            ),
            created_at=consumer.created_at,
        )

    except ConsumerNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Consumer not registered for this user",
        )
    except Exception as e:
        logger.error(f"Error getting consumer for user {user_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve consumer",
        )
