"""Rate limiting configuration using SlowAPI.

This module provides rate limiting for API endpoints to prevent abuse
and ensure fair usage of system resources.

For internal APIs, rate limits are set higher but still prevent
runaway automation or misconfigured clients.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from src.core.config import settings


def get_request_identifier(request: Request) -> str:
    """Get identifier for rate limiting.

    For internal services, we use a combination of:
    - Client IP address
    - X-API-Key header (if present)
    - X-Worker-ID header (if present)

    This allows different rate limits for different clients.

    Args:
        request: FastAPI request object

    Returns:
        String identifier for the client
    """
    # Check for API key first (internal service identification)
    api_key = request.headers.get(settings.API_KEY_HEADER, "")
    if api_key:
        return f"apikey:{api_key[:16]}"  # Use first 16 chars for privacy

    # Check for worker ID (background workers)
    worker_id = request.headers.get("X-Worker-ID", "")
    if worker_id:
        return f"worker:{worker_id}"

    # Fall back to IP address
    return get_remote_address(request)


# Create limiter instance
limiter = Limiter(
    key_func=get_request_identifier,
    default_limits=["1000/hour"],  # Default: 1000 requests per hour
    storage_uri="memory://",  # In-memory storage (use Redis for distributed)
    strategy="fixed-window",  # Fixed window strategy
)


# Rate limit presets for different endpoint types
class RateLimits:
    """Predefined rate limits for different endpoint categories."""

    # Heavy operations (automation jobs)
    JOBS_CREATE = "30/minute"  # Max 30 job creations per minute
    JOBS_BULK = "5/minute"  # Max 5 bulk operations per minute

    # Read operations (higher limits)
    READ_DEFAULT = "300/minute"  # Standard read operations
    READ_HEAVY = "60/minute"  # Heavy read operations (exports, downloads)

    # Health checks (very high limit)
    HEALTH = "1000/minute"  # Health checks need to be reliable

    # Data export (resource intensive)
    EXPORT = "10/minute"  # CSV/PDF exports

    # Consumer operations
    CONSUMER_CREATE = "20/minute"  # Consumer registration
    CONSUMER_READ = "200/minute"  # Consumer data reads


async def rate_limit_exceeded_handler(
    request: Request,
    exc: RateLimitExceeded,
) -> JSONResponse:
    """Handle rate limit exceeded errors.

    Returns a standardized JSON error response with retry information.

    Args:
        request: The request that exceeded the rate limit
        exc: The rate limit exception

    Returns:
        JSONResponse with 429 status and error details
    """
    # Extract retry-after from exception if available
    retry_after = getattr(exc, "retry_after", 60)

    return JSONResponse(
        status_code=429,
        content={
            "error": "Rate limit exceeded",
            "error_code": "RATE_LIMIT_EXCEEDED",
            "detail": str(exc.detail),
            "retry_after_seconds": retry_after,
        },
        headers={
            "Retry-After": str(retry_after),
            "X-RateLimit-Limit": str(getattr(exc, "limit", "unknown")),
        },
    )


def setup_rate_limiting(app: FastAPI) -> None:
    """Configure rate limiting for the FastAPI application.

    Adds the SlowAPI middleware and exception handler.

    Args:
        app: FastAPI application instance
    """
    # Store limiter in app state for access in routes
    app.state.limiter = limiter

    # Add middleware
    app.add_middleware(SlowAPIMiddleware)

    # Add exception handler
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
