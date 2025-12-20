"""FastAPI application factory"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.middleware import (
    LoggingMiddleware,
    RequestIDMiddleware,
    msedcl_exception_handler,
)
from src.api.routes import api_router, health
from src.core.config import settings
from src.core.database import db
from src.core.logging import get_logger, setup_logging
from src.core.metrics import setup_metrics
from src.core.rate_limit import setup_rate_limiting
from src.core.telemetry import init_telemetry
from src.utils.exceptions import MSEDCLException as MSEDCLBaseException

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan event handler"""
    # Startup
    logger.info("Application startup")
    await db.initialize()

    yield

    # Shutdown
    logger.info("Application shutdown")
    await db.close()


def create_app() -> FastAPI:
    """Create and configure FastAPI application"""
    app = FastAPI(
        title="MSEDCL Automation API",
        version="1.0.0",
        docs_url="/docs" if settings.ENVIRONMENT != "production" else None,
        openapi_url="/openapi.json" if settings.ENVIRONMENT != "production" else None,
        lifespan=lifespan,
    )

    # Setup logging
    setup_logging()
    logger.info("Starting MSEDCL Automation API v1.0.0")

    # Initialize OpenTelemetry tracing
    init_telemetry(app)

    # Setup rate limiting
    setup_rate_limiting(app)

    # Setup Prometheus metrics
    setup_metrics(app)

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
