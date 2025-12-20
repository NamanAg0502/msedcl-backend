"""Prometheus metrics for application monitoring.

This module provides metrics collection for:
- HTTP request latency and counts
- Job processing metrics
- Database connection pool stats
- Custom business metrics

Usage:
    from src.core.metrics import (
        http_requests_total,
        job_duration_seconds,
    )

    # Increment counter
    http_requests_total.labels(method="GET", endpoint="/health", status=200).inc()

    # Observe histogram
    with job_duration_seconds.labels(job_type="sync").time():
        await process_job()
"""

import time
from functools import wraps
from typing import Callable

from fastapi import FastAPI, Request, Response
from fastapi.routing import APIRoute

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)

# Try to import prometheus_client, gracefully handle if not installed
try:
    from prometheus_client import (
        CONTENT_TYPE_LATEST,
        REGISTRY,
        Counter,
        Gauge,
        Histogram,
        Info,
        generate_latest,
    )

    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logger.warning("prometheus_client not installed, metrics disabled")


# =============================================================================
# Metric Definitions
# =============================================================================

if PROMETHEUS_AVAILABLE:
    # Application info
    app_info = Info(
        "msedcl_app",
        "Application information",
    )

    # HTTP metrics
    http_requests_total = Counter(
        "msedcl_http_requests_total",
        "Total HTTP requests",
        ["method", "endpoint", "status"],
    )

    http_request_duration_seconds = Histogram(
        "msedcl_http_request_duration_seconds",
        "HTTP request duration in seconds",
        ["method", "endpoint"],
        buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
    )

    http_requests_in_progress = Gauge(
        "msedcl_http_requests_in_progress",
        "Number of HTTP requests currently in progress",
        ["method", "endpoint"],
    )

    # Job metrics
    jobs_total = Counter(
        "msedcl_jobs_total",
        "Total jobs processed",
        ["job_type", "status"],
    )

    job_duration_seconds = Histogram(
        "msedcl_job_duration_seconds",
        "Job processing duration in seconds",
        ["job_type"],
        buckets=[1.0, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0],
    )

    jobs_in_progress = Gauge(
        "msedcl_jobs_in_progress",
        "Number of jobs currently being processed",
        ["job_type"],
    )

    jobs_in_queue = Gauge(
        "msedcl_jobs_in_queue",
        "Number of jobs waiting in queue",
        ["job_type", "status"],
    )

    # Consumer metrics
    consumers_total = Gauge(
        "msedcl_consumers_total",
        "Total number of consumers",
        ["status"],
    )

    # Bill metrics
    bills_total = Gauge(
        "msedcl_bills_total",
        "Total number of bills",
    )

    bills_parsed_total = Gauge(
        "msedcl_bills_parsed_total",
        "Total number of parsed bills",
        ["validation_status"],
    )

    # CAPTCHA metrics
    captcha_attempts_total = Counter(
        "msedcl_captcha_attempts_total",
        "Total CAPTCHA solving attempts",
        ["status"],  # success, failed
    )

    captcha_solve_duration_seconds = Histogram(
        "msedcl_captcha_solve_duration_seconds",
        "CAPTCHA solving duration in seconds",
        buckets=[0.5, 1.0, 2.0, 5.0, 10.0],
    )

    # OTP metrics
    otp_fetch_total = Counter(
        "msedcl_otp_fetch_total",
        "Total OTP fetch attempts",
        ["status"],  # success, timeout, failed
    )

    otp_fetch_duration_seconds = Histogram(
        "msedcl_otp_fetch_duration_seconds",
        "OTP fetch duration in seconds",
        buckets=[5.0, 10.0, 30.0, 60.0, 90.0],
    )

    # Storage metrics
    storage_operations_total = Counter(
        "msedcl_storage_operations_total",
        "Total storage operations",
        ["operation", "status"],  # upload/download, success/failed
    )

    storage_bytes_total = Counter(
        "msedcl_storage_bytes_total",
        "Total bytes transferred to/from storage",
        ["operation"],  # upload/download
    )

    # Database metrics
    db_connections_active = Gauge(
        "msedcl_db_connections_active",
        "Number of active database connections",
    )

    db_query_duration_seconds = Histogram(
        "msedcl_db_query_duration_seconds",
        "Database query duration in seconds",
        ["operation"],  # select, insert, update, delete
        buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0],
    )


# =============================================================================
# Metrics Middleware
# =============================================================================


class MetricsMiddleware:
    """Middleware to collect HTTP request metrics."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if not PROMETHEUS_AVAILABLE:
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        method = request.method
        path = request.url.path

        # Normalize path for metrics (remove IDs)
        endpoint = self._normalize_path(path)

        # Track in-progress requests
        http_requests_in_progress.labels(method=method, endpoint=endpoint).inc()

        start_time = time.time()
        status_code = 500  # Default to error

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration = time.time() - start_time

            # Record metrics
            http_requests_total.labels(
                method=method,
                endpoint=endpoint,
                status=status_code,
            ).inc()

            http_request_duration_seconds.labels(
                method=method,
                endpoint=endpoint,
            ).observe(duration)

            http_requests_in_progress.labels(method=method, endpoint=endpoint).dec()

    def _normalize_path(self, path: str) -> str:
        """Normalize path by replacing UUIDs and IDs with placeholders."""
        import re

        # Replace UUIDs
        path = re.sub(
            r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
            "{id}",
            path,
            flags=re.IGNORECASE,
        )

        # Replace numeric IDs
        path = re.sub(r"/\d+(?=/|$)", "/{id}", path)

        return path


# =============================================================================
# Setup Functions
# =============================================================================


def setup_metrics(app: FastAPI) -> None:
    """Setup Prometheus metrics for the FastAPI application.

    Args:
        app: FastAPI application instance
    """
    if not PROMETHEUS_AVAILABLE:
        logger.warning("Prometheus metrics not available, skipping setup")
        return

    # Set application info
    app_info.info(
        {
            "version": settings.APP_VERSION,
            "environment": settings.ENVIRONMENT,
            "app_name": settings.APP_NAME,
        }
    )

    # Add metrics middleware
    app.add_middleware(MetricsMiddleware)

    # Add metrics endpoint
    @app.get("/metrics", include_in_schema=False)
    async def metrics():
        """Prometheus metrics endpoint."""
        from starlette.responses import Response

        return Response(
            content=generate_latest(REGISTRY),
            media_type=CONTENT_TYPE_LATEST,
        )

    logger.info("Prometheus metrics initialized at /metrics")


# =============================================================================
# Helper Functions
# =============================================================================


def track_job_metrics(job_type: str):
    """Decorator to track job execution metrics.

    Usage:
        @track_job_metrics("sync")
        async def process_sync_job(job):
            ...
    """

    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            if not PROMETHEUS_AVAILABLE:
                return await func(*args, **kwargs)

            jobs_in_progress.labels(job_type=job_type).inc()
            start_time = time.time()
            status = "success"

            try:
                result = await func(*args, **kwargs)
                return result
            except Exception as e:
                status = "failed"
                raise
            finally:
                duration = time.time() - start_time
                jobs_in_progress.labels(job_type=job_type).dec()
                jobs_total.labels(job_type=job_type, status=status).inc()
                job_duration_seconds.labels(job_type=job_type).observe(duration)

        return wrapper

    return decorator


def record_captcha_attempt(success: bool, duration: float) -> None:
    """Record a CAPTCHA solving attempt.

    Args:
        success: Whether the CAPTCHA was solved successfully
        duration: Time taken to solve in seconds
    """
    if not PROMETHEUS_AVAILABLE:
        return

    status = "success" if success else "failed"
    captcha_attempts_total.labels(status=status).inc()
    captcha_solve_duration_seconds.observe(duration)


def record_otp_fetch(status: str, duration: float) -> None:
    """Record an OTP fetch attempt.

    Args:
        status: Result status (success, timeout, failed)
        duration: Time taken to fetch in seconds
    """
    if not PROMETHEUS_AVAILABLE:
        return

    otp_fetch_total.labels(status=status).inc()
    otp_fetch_duration_seconds.observe(duration)


def record_storage_operation(
    operation: str,
    success: bool,
    bytes_transferred: int = 0,
) -> None:
    """Record a storage operation.

    Args:
        operation: Type of operation (upload, download)
        success: Whether the operation succeeded
        bytes_transferred: Number of bytes transferred
    """
    if not PROMETHEUS_AVAILABLE:
        return

    status = "success" if success else "failed"
    storage_operations_total.labels(operation=operation, status=status).inc()

    if bytes_transferred > 0:
        storage_bytes_total.labels(operation=operation).inc(bytes_transferred)
