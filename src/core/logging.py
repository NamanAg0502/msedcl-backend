"""Logging configuration with secret masking support.

This module provides logging setup with:
- Color-coded console output for development
- JSON structured logging for production
- Automatic secret masking to prevent credential leakage
"""

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from src.core.config import settings
from src.core.secret_filter import SecretMaskingFilter, mask_secrets_in_string


class ColorFormatter(logging.Formatter):
    """Formatter that colorizes log parts and puts level first."""

    RESET = "\033[0m"
    LEVEL_COLORS = {
        "DEBUG": "\033[36m",  # cyan
        "INFO": "\033[32m",  # green
        "WARNING": "\033[33m",  # yellow
        "ERROR": "\033[31m",  # red
        "CRITICAL": "\033[41m",  # red background
    }
    TIME_COLOR = "\033[90m"  # bright black
    NAME_COLOR = "\033[35m"  # magenta
    MESSAGE_COLOR = "\033[97m"  # bright white

    def format(self, record: logging.LogRecord) -> str:
        level_color = self.LEVEL_COLORS.get(record.levelname, "")
        asctime = self.formatTime(record, self.datefmt)
        message = record.getMessage()

        # Mask secrets in message
        message = mask_secrets_in_string(message)

        if record.exc_info:
            message = f"{message}\n{self.formatException(record.exc_info)}"
        if record.stack_info:
            message = f"{message}\n{self.formatStack(record.stack_info)}"

        return (
            f"{level_color}{record.levelname}{self.RESET} "
            f"{self.TIME_COLOR}{asctime}{self.RESET} "
            f"{self.NAME_COLOR}{record.name}{self.RESET} "
            f"{self.MESSAGE_COLOR}{message}{self.RESET}"
        )


class JSONFormatter(logging.Formatter):
    """JSON formatter for structured logging in production.

    Outputs logs as JSON objects with automatic secret masking.
    """

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": mask_secrets_in_string(record.getMessage()),
        }

        # Add extra fields (excluding standard LogRecord attributes)
        standard_attrs = {
            "name",
            "msg",
            "args",
            "created",
            "filename",
            "funcName",
            "levelname",
            "levelno",
            "lineno",
            "module",
            "msecs",
            "pathname",
            "process",
            "processName",
            "relativeCreated",
            "stack_info",
            "exc_info",
            "exc_text",
            "thread",
            "threadName",
            "taskName",
            "message",
        }

        for key, value in record.__dict__.items():
            if key not in standard_attrs and not key.startswith("_"):
                log_data[key] = value

        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data, default=str)


def setup_logging() -> None:
    """Configure application logging with secret masking.

    Sets up logging based on environment:
    - Development: Color-coded console output
    - Production: JSON structured logging

    All loggers automatically mask sensitive data.
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(settings.LOG_LEVEL)

    # Remove existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(settings.LOG_LEVEL)

    # Add secret masking filter to handler
    console_handler.addFilter(SecretMaskingFilter())

    # Choose formatter based on environment/config
    if settings.LOG_FORMAT == "json" and settings.ENVIRONMENT == "production":
        formatter = JSONFormatter()
    else:
        formatter = ColorFormatter(datefmt="%H:%M:%S")

    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # Set third-party loggers to reduce noise
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("playwright").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.LoggerAdapter:
    """Get a logger instance with context support.

    Args:
        name: Logger name (typically __name__)

    Returns:
        LoggerAdapter that supports extra context fields
    """
    logger = logging.getLogger(name)
    return logging.LoggerAdapter(logger, {})
