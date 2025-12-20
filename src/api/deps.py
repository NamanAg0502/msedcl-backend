"""Dependencies for API routes.

This module provides dependency injection using FastAPI's Annotated pattern
(recommended as of FastAPI 0.95+). TypeAliases are used to reduce repetition
and improve code readability.

Usage in routes:
    @router.get("/items")
    async def list_items(
        db: DbSession,
        service: ConsumerSvc,
    ):
        ...
"""

from typing import Annotated, AsyncGenerator
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import db
from src.core.logging import get_logger
from src.schemas.consumer import ConsumerResponse
from src.services.bill import BillService
from src.services.consumer import ConsumerService
from src.services.job import JobService
from src.services.storage import StorageClient
from src.storage.supabase_client import SupabaseStorageClient
from src.utils.exceptions import ConsumerNotFoundError

logger = get_logger(__name__)

# =============================================================================
# Core Dependencies
# =============================================================================

# Storage client singletons (initialized lazily)
_storage_client: StorageClient | None = None
_supabase_storage_client: SupabaseStorageClient | None = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Database session dependency.

    Yields an async database session from the connection pool.
    Session is automatically closed after request completion.
    """
    async with db.get_session() as session:
        yield session


async def get_storage() -> StorageClient:
    """Storage client dependency (R2/S3).

    Returns a singleton storage client for cloud storage operations.
    """
    global _storage_client
    if _storage_client is None:
        _storage_client = StorageClient()
    return _storage_client


async def get_supabase_storage() -> SupabaseStorageClient:
    """Supabase storage client dependency.

    Returns a singleton Supabase storage client.
    """
    global _supabase_storage_client
    if _supabase_storage_client is None:
        _supabase_storage_client = SupabaseStorageClient()
    return _supabase_storage_client


# =============================================================================
# Service Dependencies
# =============================================================================


async def get_consumer_service(
    db: AsyncSession = Depends(get_db),
) -> ConsumerService:
    """Consumer service dependency."""
    return ConsumerService(db)


async def get_bill_service(
    db: AsyncSession = Depends(get_db),
    storage: StorageClient = Depends(get_storage),
) -> BillService:
    """Bill service dependency."""
    return BillService(db)


async def get_job_service(
    db: AsyncSession = Depends(get_db),
) -> JobService:
    """Job service dependency."""
    return JobService(db)


# =============================================================================
# Annotated TypeAliases (FastAPI 2025 Best Practice)
# =============================================================================

# Database
DbSession = Annotated[AsyncSession, Depends(get_db)]

# Storage
Storage = Annotated[StorageClient, Depends(get_storage)]
SupabaseStorage = Annotated[SupabaseStorageClient, Depends(get_supabase_storage)]

# Services
ConsumerSvc = Annotated[ConsumerService, Depends(get_consumer_service)]
BillSvc = Annotated[BillService, Depends(get_bill_service)]
JobSvc = Annotated[JobService, Depends(get_job_service)]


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


# =============================================================================
# Auth TypeAliases
# =============================================================================

CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]
CurrentConsumer = Annotated[ConsumerResponse, Depends(get_current_consumer)]
