"""API middleware"""

import uuid
import time
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.core.logging import get_logger
from src.utils.exceptions import MSEDCLException as MSEDCLBaseException
from src.schemas.common import ErrorResponse

logger = get_logger(__name__)


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Middleware to add X-Request-ID header to requests"""

    async def dispatch(self, request: Request, call_next):
        # Generate or use existing request ID
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware to log request/response"""

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        request_id = getattr(request.state, "request_id", "unknown")

        # Log request
        logger.info(
            f"Request: {request.method} {request.url.path}",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "client": request.client.host if request.client else None,
            },
        )

        try:
            response = await call_next(request)
            process_time = time.time() - start_time

            # Log response
            logger.info(
                f"Response: {request.method} {request.url.path} - {response.status_code}",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "process_time": process_time,
                },
            )

            # Add timing header
            response.headers["X-Process-Time"] = f"{process_time:.4f}"
            return response

        except Exception as e:
            process_time = time.time() - start_time
            logger.error(
                f"Request failed: {request.method} {request.url.path} - {str(e)}",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "error": str(e),
                    "process_time": process_time,
                },
                exc_info=True,
            )
            raise


class TimingMiddleware(BaseHTTPMiddleware):
    """Middleware to add request timing headers (legacy compatibility)"""

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time
        response.headers["X-Process-Time"] = str(process_time)
        return response


async def msedcl_exception_handler(
    request: Request, exc: MSEDCLBaseException
) -> JSONResponse:
    """Convert domain exceptions to HTTP responses"""
    status_map = {
        "NOT_FOUND": 404,
        "DUPLICATE": 409,
        "VALIDATION_ERROR": 422,
        "DATABASE_ERROR": 500,
        "STORAGE_ERROR": 500,
    }

    # Map exception types to error codes
    error_code_map = {
        "ConsumerNotFoundError": "NOT_FOUND",
        "BillNotFoundError": "NOT_FOUND",
        "JobNotFoundError": "NOT_FOUND",
        "DuplicateConsumerError": "DUPLICATE",
        "DuplicateBillError": "DUPLICATE",
        "ValidationError": "VALIDATION_ERROR",
        "DatabaseError": "DATABASE_ERROR",
        "StorageException": "STORAGE_ERROR",
    }

    error_code = error_code_map.get(exc.__class__.__name__, "DATABASE_ERROR")
    status_code = status_map.get(error_code, 500)

    logger.warning(
        f"MSEDCL exception: {exc.__class__.__name__} - {str(exc)}",
        extra={
            "error_code": error_code,
            "exception_type": exc.__class__.__name__,
        },
    )

    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(
            error=str(exc),
            error_code=error_code,
        ).model_dump(),
    )
