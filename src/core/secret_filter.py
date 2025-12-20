"""Secret masking filter for logging.

This module provides utilities to mask sensitive data in logs to prevent
accidental exposure of credentials, tokens, and other secrets.
"""

import logging
import re
from typing import Any

# Patterns for sensitive field names (case-insensitive)
SENSITIVE_FIELD_PATTERNS = [
    r"password",
    r"passwd",
    r"secret",
    r"token",
    r"api_key",
    r"apikey",
    r"api-key",
    r"authorization",
    r"auth",
    r"credential",
    r"private_key",
    r"privatekey",
    r"access_key",
    r"accesskey",
    r"session_id",
    r"sessionid",
    r"cookie",
    r"otp",
    r"pin",
    r"cvv",
    r"ssn",
]

# Compile patterns for efficiency
_SENSITIVE_PATTERN = re.compile(
    r"(" + "|".join(SENSITIVE_FIELD_PATTERNS) + r")",
    re.IGNORECASE,
)

# Pattern to detect potential secrets in string values
_SECRET_VALUE_PATTERNS = [
    # JWT tokens
    re.compile(r"eyJ[a-zA-Z0-9_-]*\.eyJ[a-zA-Z0-9_-]*\.[a-zA-Z0-9_-]*"),
    # API keys (common formats)
    re.compile(r"sk[-_][a-zA-Z0-9]{20,}"),
    re.compile(r"pk[-_][a-zA-Z0-9]{20,}"),
    # Bearer tokens in strings
    re.compile(r"Bearer\s+[a-zA-Z0-9_-]{20,}"),
    # Basic auth
    re.compile(r"Basic\s+[a-zA-Z0-9+/=]{10,}"),
]

MASK = "***MASKED***"
PARTIAL_MASK_LENGTH = 4  # Show first N characters


def is_sensitive_key(key: str) -> bool:
    """Check if a key name indicates sensitive data.

    Args:
        key: The field/key name to check

    Returns:
        True if the key appears to contain sensitive data
    """
    if not isinstance(key, str):
        return False
    return bool(_SENSITIVE_PATTERN.search(key))


def mask_value(value: Any, show_partial: bool = False) -> str:
    """Mask a sensitive value.

    Args:
        value: The value to mask
        show_partial: If True, show first few characters

    Returns:
        Masked string representation
    """
    if value is None:
        return "None"

    str_value = str(value)
    if not str_value:
        return ""

    if show_partial and len(str_value) > PARTIAL_MASK_LENGTH:
        return f"{str_value[:PARTIAL_MASK_LENGTH]}...{MASK}"

    return MASK


def mask_secrets_in_string(text: str) -> str:
    """Mask potential secrets found in a string.

    Args:
        text: The text to scan and mask

    Returns:
        Text with secrets masked
    """
    if not isinstance(text, str):
        return text

    result = text
    for pattern in _SECRET_VALUE_PATTERNS:
        result = pattern.sub(MASK, result)

    return result


def mask_dict(data: dict, show_partial: bool = False) -> dict:
    """Recursively mask sensitive values in a dictionary.

    Args:
        data: Dictionary to mask
        show_partial: If True, show first few characters of masked values

    Returns:
        New dictionary with sensitive values masked
    """
    if not isinstance(data, dict):
        return data

    masked = {}
    for key, value in data.items():
        if is_sensitive_key(key):
            masked[key] = mask_value(value, show_partial)
        elif isinstance(value, dict):
            masked[key] = mask_dict(value, show_partial)
        elif isinstance(value, list):
            masked[key] = [
                mask_dict(item, show_partial) if isinstance(item, dict) else item
                for item in value
            ]
        elif isinstance(value, str):
            masked[key] = mask_secrets_in_string(value)
        else:
            masked[key] = value

    return masked


class SecretMaskingFilter(logging.Filter):
    """Logging filter that masks sensitive data in log records.

    This filter processes log records and masks sensitive information
    in the message and extra fields before they are emitted.

    Usage:
        logger = logging.getLogger(__name__)
        logger.addFilter(SecretMaskingFilter())
    """

    def __init__(self, name: str = "", show_partial: bool = False):
        """Initialize the filter.

        Args:
            name: Filter name
            show_partial: If True, show first few characters of masked values
        """
        super().__init__(name)
        self.show_partial = show_partial

    def filter(self, record: logging.LogRecord) -> bool:
        """Filter and mask sensitive data in log record.

        Args:
            record: The log record to process

        Returns:
            True (always allows the record through after masking)
        """
        # Mask the message
        if hasattr(record, "msg") and isinstance(record.msg, str):
            record.msg = mask_secrets_in_string(record.msg)

        # Mask args if present
        if hasattr(record, "args") and record.args:
            if isinstance(record.args, dict):
                record.args = mask_dict(record.args, self.show_partial)
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    mask_secrets_in_string(str(arg)) if isinstance(arg, str) else arg
                    for arg in record.args
                )

        # Mask extra fields
        for key in list(vars(record).keys()):
            if is_sensitive_key(key):
                setattr(record, key, mask_value(getattr(record, key), self.show_partial))
                setattr(
                    record, key, mask_value(getattr(record, key), self.show_partial)
                )
        return True


def create_masked_logger(
    name: str,
    level: int = logging.INFO,
    show_partial: bool = False,
) -> logging.Logger:
    """Create a logger with secret masking enabled.

    Args:
        name: Logger name
        level: Logging level
        show_partial: If True, show first few characters of masked values

    Returns:
        Logger with SecretMaskingFilter applied
    """
    logger = logging.getLogger(name)
    logger.setLevel(level)
    logger.addFilter(SecretMaskingFilter(show_partial=show_partial))
    return logger
