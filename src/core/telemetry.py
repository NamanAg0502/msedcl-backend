"""OpenTelemetry integration for distributed tracing and observability.

This module provides OpenTelemetry integration for:
- Distributed tracing across services
- Automatic instrumentation for FastAPI, SQLAlchemy, HTTPX
- Log correlation with trace IDs
- Export to various backends (Jaeger, Tempo, OTLP collectors)

Usage:
    from src.core.telemetry import init_telemetry, get_tracer

    # In application startup
    init_telemetry(app)

    # In your code
    tracer = get_tracer(__name__)
    with tracer.start_as_current_span("my_operation"):
        # your code here
"""

from contextlib import contextmanager
from typing import Optional

from fastapi import FastAPI

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)

# Check if OpenTelemetry is available
try:
    from opentelemetry import trace
    from opentelemetry.sdk.resources import SERVICE_NAME, SERVICE_VERSION, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    from opentelemetry.trace import Status, StatusCode
    from opentelemetry.trace.propagation.tracecontext import (
        TraceContextTextMapPropagator,
    )

    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False
    logger.warning("OpenTelemetry not installed, tracing disabled")


def init_telemetry(app: Optional[FastAPI] = None) -> bool:
    """Initialize OpenTelemetry tracing.

    Args:
        app: Optional FastAPI application for auto-instrumentation

    Returns:
        True if initialized successfully, False otherwise
    """
    if not OTEL_AVAILABLE:
        logger.info("OpenTelemetry not available, skipping initialization")
        return False

    if not settings.OTEL_ENABLED:
        logger.info("OpenTelemetry disabled via config, skipping initialization")
        return False

    try:
        # Create resource with service information
        resource = Resource.create(
            {
                SERVICE_NAME: settings.APP_NAME,
                SERVICE_VERSION: settings.APP_VERSION,
                "deployment.environment": settings.ENVIRONMENT,
            }
        )

        # Create tracer provider
        provider = TracerProvider(resource=resource)

        # Add exporters based on configuration
        if settings.OTEL_EXPORTER_OTLP_ENDPOINT:
            # OTLP exporter for production (Jaeger, Tempo, etc.)
            try:
                from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                    OTLPSpanExporter,
                )

                otlp_exporter = OTLPSpanExporter(
                    endpoint=settings.OTEL_EXPORTER_OTLP_ENDPOINT,
                    insecure=settings.OTEL_EXPORTER_OTLP_INSECURE,
                )
                provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
                logger.info(
                    f"OTLP exporter configured: {settings.OTEL_EXPORTER_OTLP_ENDPOINT}"
                )
            except Exception as e:
                logger.warning(f"Failed to configure OTLP exporter: {e}")

        if settings.ENVIRONMENT == "development":
            # Console exporter for development debugging
            console_exporter = ConsoleSpanExporter()
            provider.add_span_processor(BatchSpanProcessor(console_exporter))
            logger.info("Console span exporter enabled for development")

        # Set the tracer provider
        trace.set_tracer_provider(provider)

        # Auto-instrument FastAPI if app provided
        if app:
            _instrument_fastapi(app)

        # Auto-instrument other libraries
        _instrument_libraries()

        logger.info(
            "OpenTelemetry initialized",
            extra={
                "service_name": settings.APP_NAME,
                "environment": settings.ENVIRONMENT,
            },
        )
        return True

    except Exception as e:
        logger.error(f"Failed to initialize OpenTelemetry: {e}")
        return False


def _instrument_fastapi(app: FastAPI) -> None:
    """Instrument FastAPI application."""
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(
            app,
            excluded_urls="health,health/ready,health/live,metrics",
        )
        logger.debug("FastAPI instrumentation enabled")
    except Exception as e:
        logger.warning(f"Failed to instrument FastAPI: {e}")


def _instrument_libraries() -> None:
    """Instrument common libraries."""
    # SQLAlchemy
    try:
        from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

        SQLAlchemyInstrumentor().instrument()
        logger.debug("SQLAlchemy instrumentation enabled")
    except Exception as e:
        logger.debug(f"SQLAlchemy instrumentation skipped: {e}")

    # HTTPX (for async HTTP calls)
    try:
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

        HTTPXClientInstrumentor().instrument()
        logger.debug("HTTPX instrumentation enabled")
    except Exception as e:
        logger.debug(f"HTTPX instrumentation skipped: {e}")

    # Logging (adds trace context to logs)
    try:
        from opentelemetry.instrumentation.logging import LoggingInstrumentor

        LoggingInstrumentor().instrument(set_logging_format=True)
        logger.debug("Logging instrumentation enabled")
    except Exception as e:
        logger.debug(f"Logging instrumentation skipped: {e}")


def get_tracer(name: str):
    """Get a tracer instance for manual instrumentation.

    Args:
        name: Tracer name (typically __name__)

    Returns:
        Tracer instance (or no-op tracer if OTEL not available)
    """
    if not OTEL_AVAILABLE:
        # Return a no-op tracer
        return _NoOpTracer()

    return trace.get_tracer(name)


def get_current_trace_id() -> Optional[str]:
    """Get the current trace ID for log correlation.

    Returns:
        Trace ID as hex string, or None if no active span
    """
    if not OTEL_AVAILABLE:
        return None

    span = trace.get_current_span()
    if span and span.is_recording():
        return format(span.get_span_context().trace_id, "032x")
    return None


def get_current_span_id() -> Optional[str]:
    """Get the current span ID.

    Returns:
        Span ID as hex string, or None if no active span
    """
    if not OTEL_AVAILABLE:
        return None

    span = trace.get_current_span()
    if span and span.is_recording():
        return format(span.get_span_context().span_id, "016x")
    return None


@contextmanager
def create_span(name: str, attributes: Optional[dict] = None):
    """Create a new span for manual tracing.

    Usage:
        with create_span("process_bill", {"bill_id": "123"}):
            # your code here

    Args:
        name: Span name
        attributes: Optional attributes to attach

    Yields:
        The created span
    """
    if not OTEL_AVAILABLE:
        yield None
        return

    tracer = trace.get_tracer(__name__)
    with tracer.start_as_current_span(name) as span:
        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)
        yield span


def record_exception(
    exception: Exception,
    attributes: Optional[dict] = None,
) -> None:
    """Record an exception in the current span.

    Args:
        exception: The exception to record
        attributes: Optional additional attributes
    """
    if not OTEL_AVAILABLE:
        return

    span = trace.get_current_span()
    if span and span.is_recording():
        span.record_exception(exception)
        span.set_status(Status(StatusCode.ERROR, str(exception)))

        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)


def add_span_attributes(**attributes) -> None:
    """Add attributes to the current span.

    Args:
        **attributes: Key-value pairs to add
    """
    if not OTEL_AVAILABLE:
        return

    span = trace.get_current_span()
    if span and span.is_recording():
        for key, value in attributes.items():
            span.set_attribute(key, value)


class _NoOpTracer:
    """No-op tracer for when OpenTelemetry is not available."""

    @contextmanager
    def start_as_current_span(self, name: str, **kwargs):
        yield _NoOpSpan()

    def start_span(self, name: str, **kwargs):
        return _NoOpSpan()


class _NoOpSpan:
    """No-op span for when OpenTelemetry is not available."""

    def set_attribute(self, key: str, value) -> None:
        pass

    def set_status(self, status) -> None:
        pass

    def record_exception(self, exception: Exception) -> None:
        pass

    def end(self) -> None:
        pass

    def is_recording(self) -> bool:
        return False
