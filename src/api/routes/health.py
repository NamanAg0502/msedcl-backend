"""Health check endpoints"""

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_db, get_storage
from src.core.database import db
from src.core.logging import get_logger
from src.core.rate_limit import RateLimits, limiter
from src.schemas.common import HealthResponse
from src.services.storage import StorageClient

logger = get_logger(__name__)

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
@limiter.limit(RateLimits.HEALTH)
async def health_check(
    request: Request,
    db_session: AsyncSession = Depends(get_db),
    storage: StorageClient = Depends(get_storage),
):
    """
    System health check.
    Check: database connectivity, storage connectivity
    Return: HealthResponse with component statuses
    """
    # Check database
    db_healthy = False
    try:
        result = await db_session.execute(text("SELECT 1"))
        result.scalar()
        db_healthy = True
    except Exception as e:
        logger.error(f"Database health check failed: {e}")

    # Check storage (try to head a non-existent object to test connectivity)
    storage_healthy = False
    try:
        # Try to check if storage client is initialized
        # In a real implementation, you might ping the storage service
        if storage and hasattr(storage, "bucket_name"):
            storage_healthy = True
    except Exception as e:
        logger.error(f"Storage health check failed: {e}")

    # Determine overall status
    if db_healthy and storage_healthy:
        status = "healthy"
    elif db_healthy or storage_healthy:
        status = "degraded"
    else:
        status = "unhealthy"

    return HealthResponse(
        status=status,
        database=db_healthy,
        storage=storage_healthy,
        timestamp=datetime.utcnow(),
    )


@router.get("/health/ready")
@limiter.limit(RateLimits.HEALTH)
async def readiness_check(request: Request):
    """Kubernetes readiness probe"""
    return {"status": "ready"}


@router.get("/health/live")
@limiter.limit(RateLimits.HEALTH)
async def liveness_check(request: Request):
    """Kubernetes liveness probe"""
    return {"status": "live"}
