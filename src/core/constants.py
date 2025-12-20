"""Application constants.

This module centralizes magic numbers and configuration constants
used throughout the application. Constants are organized by domain
for easy discovery and maintenance.

Usage:
    from src.core.constants import BillingConstants, CaptchaConstants

    if days_since_last_sync >= BillingConstants.BILLING_CYCLE_DAYS:
        # trigger sync
"""

from typing import Final


class BillingConstants:
    """Constants related to MSEDCL billing cycles and operations."""

    # MSEDCL billing cycle duration in days
    BILLING_CYCLE_DAYS: Final[int] = 37

    # Maximum number of historical bills to download during registration
    MAX_HISTORICAL_BILLS: Final[int] = 24  # ~2 years of monthly bills

    # Bill date format used in MSEDCL portal
    BILL_DATE_FORMAT: Final[str] = "%d-%m-%Y"

    # Billing month format for storage paths
    BILLING_MONTH_FORMAT: Final[str] = "%Y-%m"


class CaptchaConstants:
    """Constants for CAPTCHA solving configuration.

    These values are research-backed from POC testing.
    """

    # OCR confidence threshold (65% from research)
    CONFIDENCE_THRESHOLD: Final[float] = 0.65

    # Image preprocessing settings
    TARGET_HEIGHT: Final[int] = 300  # POC-proven optimal height for upscaling
    UPSCALE_TARGET_HEIGHT_PX: Final[int] = 300  # Alias for compatibility
    MIN_SCALE_FACTOR: Final[int] = 2  # Minimum upscaling factor
    MAX_SCALE_FACTOR: Final[int] = 6  # Maximum upscaling factor
    UPSCALE_MAX_FACTOR: Final[int] = 6  # Alias for compatibility

    # Padding settings (prevents edge character clipping)
    PADDING_SIZE: Final[int] = 15  # Standard padding in pixels
    LEFT_EXTRA_PADDING: Final[int] = 30  # Extra left padding for first character

    # Auto-inversion threshold (70% dark pixel ratio triggers inversion)
    DARK_THRESHOLD: Final[float] = 0.70
    AUTO_INVERT_THRESHOLD: Final[float] = 0.70  # Alias for compatibility

    # Edge protection width in pixels
    EDGE_PROTECTION_WIDTH: Final[int] = 30
    EDGE_PROTECTION_WIDTH_PX: Final[int] = 30  # Alias for compatibility

    # Denoising kernel sizes
    MEDIAN_KERNEL_SIZE: Final[int] = 3  # 3x3 kernel
    MEDIAN_BLUR_KERNEL: Final[int] = 3  # Alias for compatibility
    MORPHOLOGY_KERNEL_SIZE: Final[int] = 2  # 2x2 kernel
    MORPHOLOGY_KERNEL: Final[int] = 2  # Alias for compatibility

    # Expected CAPTCHA character length
    CHARACTER_LENGTH: Final[int] = 6


class RetryConstants:
    """Constants for retry logic and backoff strategies."""

    # CAPTCHA solving retries
    MAX_CAPTCHA_RETRIES: Final[int] = 3

    # OTP submission retries
    MAX_OTP_RETRIES: Final[int] = 3

    # Full workflow retries
    MAX_WORKFLOW_RETRIES: Final[int] = 2

    # Account lock settings
    ACCOUNT_LOCK_THRESHOLD: Final[int] = 5  # Failed attempts before lock
    ACCOUNT_LOCK_DURATION_MINUTES: Final[int] = 30

    # Job retry settings
    MAX_JOB_RETRIES: Final[int] = 5
    BACKOFF_MAX_MINUTES: Final[int] = 1440  # 24 hours maximum backoff


class TimeoutConstants:
    """Timeout values in various units."""

    # OTP timeout
    OTP_TIMEOUT_SECONDS: Final[int] = 90
    OTP_POLL_INTERVAL_SECONDS: Final[int] = 5

    # Browser automation timeouts
    PAGE_LOAD_TIMEOUT_MS: Final[int] = 30000  # 30 seconds
    ELEMENT_WAIT_TIMEOUT_MS: Final[int] = 10000  # 10 seconds
    NAVIGATION_TIMEOUT_MS: Final[int] = 60000  # 60 seconds

    # Inter-action delays (in seconds)
    DEFAULT_ACTION_DELAY: Final[float] = 2.0
    FAST_ACTION_DELAY: Final[float] = 0.5
    SLOW_ACTION_DELAY: Final[float] = 5.0

    # Worker polling
    WORKER_POLL_INTERVAL_SECONDS: Final[int] = 5
    STUCK_JOB_TIMEOUT_MINUTES: Final[int] = 15


class StorageConstants:
    """Constants for cloud storage operations."""

    # Presigned URL expiration
    PRESIGNED_URL_EXPIRY_SECONDS: Final[int] = 3600  # 1 hour

    # File size limits
    MAX_PDF_SIZE_BYTES: Final[int] = 50 * 1024 * 1024  # 50 MB

    # Storage path patterns
    BILLS_PATH_PREFIX: Final[str] = "bills"
    SESSIONS_PATH_PREFIX: Final[str] = "sessions"


class PaginationConstants:
    """Constants for API pagination."""

    # Default page size
    DEFAULT_PAGE_SIZE: Final[int] = 20

    # Maximum page size
    MAX_PAGE_SIZE: Final[int] = 100

    # Export limits
    DEFAULT_EXPORT_LIMIT: Final[int] = 10000
    MAX_EXPORT_LIMIT: Final[int] = 50000


class ParserConstants:
    """Constants for PDF parsing and extraction."""

    # Number of fields extracted from MSEDCL bills
    TOTAL_PARSED_FIELDS: Final[int] = 218

    # Confidence score thresholds
    HIGH_CONFIDENCE_THRESHOLD: Final[float] = 0.95
    MEDIUM_CONFIDENCE_THRESHOLD: Final[float] = 0.80
    LOW_CONFIDENCE_THRESHOLD: Final[float] = 0.50

    # TOD (Time of Day) zone count
    TOD_ZONE_COUNT: Final[int] = 4

    # Solar tariff time slots
    SOLAR_TIME_SLOTS: Final[int] = 4


class PortalConstants:
    """Constants for MSEDCL portal interactions."""

    # Portal URLs
    LOGIN_URL: Final[str] = "https://www.mahadiscom.in/wss/portal/Login"
    REGISTRATION_URL: Final[str] = "https://www.mahadiscom.in/wss/portal/Registration"

    # Portal-specific values
    OTP_SENDER_DOMAIN: Final[str] = "msedcl"

    # Consumer number format
    CONSUMER_NUMBER_LENGTH: Final[int] = 12


class DatabaseConstants:
    """Constants for database configuration."""

    # Connection pool settings
    DEFAULT_POOL_SIZE: Final[int] = 20
    DEFAULT_MAX_OVERFLOW: Final[int] = 10
    DEFAULT_POOL_RECYCLE_SECONDS: Final[int] = 3600  # 1 hour

    # Schema name
    DEFAULT_SCHEMA: Final[str] = "msedcl"


# Convenience exports for commonly used constants
BILLING_CYCLE_DAYS = BillingConstants.BILLING_CYCLE_DAYS
MAX_CAPTCHA_RETRIES = RetryConstants.MAX_CAPTCHA_RETRIES
MAX_OTP_RETRIES = RetryConstants.MAX_OTP_RETRIES
OTP_TIMEOUT_SECONDS = TimeoutConstants.OTP_TIMEOUT_SECONDS
PAGE_LOAD_TIMEOUT_MS = TimeoutConstants.PAGE_LOAD_TIMEOUT_MS
CAPTCHA_CONFIDENCE_THRESHOLD = CaptchaConstants.CONFIDENCE_THRESHOLD
