"""FastAPI application factory"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from src.core.config import settings
from src.core.logging import setup_logging, get_logger
from src.core.database import db
from src.api.routes import api_router
from src.api.routes import health
from src.api.middleware import (
    RequestIDMiddleware,
    LoggingMiddleware,
    msedcl_exception_handler,
)
from src.utils.exceptions import MSEDCLException as MSEDCLBaseException

logger = get_logger(__name__)


def create_app() -> FastAPI:
    """Create and configure FastAPI application"""
    app = FastAPI(
        title="MSEDCL Automation API",
        version="1.0.0",
        docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
        openapi_url="/openapi.json" if settings.ENVIRONMENT != "production" else None,
    )

    # Setup logging
    setup_logging()
    logger.info(f"Starting MSEDCL Automation API v1.0.0")

    # Add middleware (order matters - first added is outermost)
    # Request ID middleware (adds X-Request-ID header)
    app.add_middleware(RequestIDMiddleware)

    # Logging middleware (logs request/response)
    app.add_middleware(LoggingMiddleware)

    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routers
    # Health routes at root level
    app.include_router(health.router)

    # API routes under /api/v1 prefix
    app.include_router(api_router, prefix="/api/v1")

    # Exception handlers
    app.add_exception_handler(MSEDCLBaseException, msedcl_exception_handler)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ):
        """Handle Pydantic validation errors"""
        logger.warning(f"Validation error: {exc.errors()}")
        return JSONResponse(
            status_code=422,
            content={
                "error": "Validation error",
                "error_code": "VALIDATION_ERROR",
                "details": exc.errors(),
            },
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception):
        """Handle unexpected exceptions"""
        logger.error(f"Unhandled exception: {exc}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal server error",
                "error_code": "INTERNAL_ERROR",
            },
        )

    # Lifecycle events
    @app.on_event("startup")
    async def startup():
        """Application startup"""
        logger.info("Application startup")
        # Initialize database
        await db.initialize()

    @app.on_event("shutdown")
    async def shutdown():
        """Application shutdown"""
        logger.info("Application shutdown")
        # Close database connections
        await db.close()

    # Root endpoint
    @app.get("/")
    async def root():
        """Root endpoint"""
        return {
            "name": "MSEDCL Automation API",
            "version": "1.0.0",
            "docs": "/docs" if settings.ENVIRONMENT != "production" else None,
        }

    return app


app = create_app()
