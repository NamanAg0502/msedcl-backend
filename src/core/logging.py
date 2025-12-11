"""Logging configuration"""

import json
import logging
import sys
from datetime import datetime, timezone

from src.core.config import settings


def setup_logging() -> None:
    """Configure application logging"""
    root_logger = logging.getLogger()
    root_logger.setLevel(settings.LOG_LEVEL)

    class ColorFormatter(logging.Formatter):
        """Formatter that colorizes log parts and puts level first"""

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

    # Remove existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(settings.LOG_LEVEL)

    formatter = ColorFormatter(datefmt="%H:%M:%S")

    console_handler.setFormatter(formatter)
    root_logger.addHandler(console_handler)

    # Set third-party loggers
    logging.getLogger("sqlalchemy").setLevel(logging.WARNING)
    logging.getLogger("asyncio").setLevel(logging.WARNING)
    logging.getLogger("playwright").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.LoggerAdapter:
    """Get a logger instance"""
    logger = logging.getLogger(name)
    return logging.LoggerAdapter(logger, {})
