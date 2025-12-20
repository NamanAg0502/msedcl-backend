"""Configuration management using Pydantic v2"""

from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables"""

    # App
    APP_NAME: str = "MSEDCL Bill Automation"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = False
    ENVIRONMENT: Literal["development", "staging", "production"] = "development"

    # API
    API_V1_STR: str = "/api/v1"
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:8000"]

    # Database
    DATABASE_URL: str = ""  # postgresql://user:password@host:port/dbname
    DATABASE_SCHEMA: str = "msedlc"  # Database schema name (default: msedlc)
    DATABASE_ECHO: bool = False
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10
    DATABASE_POOL_RECYCLE: int = 3600

    # Supabase
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""
    SUPABASE_SERVICE_KEY: str = ""

    # Cloudflare R2
    R2_ACCOUNT_ID: str = ""
    R2_ACCESS_KEY_ID: str = ""
    R2_SECRET_ACCESS_KEY: str = ""
    R2_BUCKET_NAME: str = "msedcl-bills"
    R2_PUBLIC_URL: str = ""

    # Browser Automation
    PLAYWRIGHT_HEADLESS: bool = True
    PLAYWRIGHT_SLOW_MO: int = 0  # milliseconds
    PLAYWRIGHT_TIMEOUT: int = 30000  # 30 seconds

    # OCR
    PADDLE_OCR_USE_GPU: bool = False
    PADDLE_OCR_LANG: list[str] = ["en"]
    PADDLE_OCR_MODEL_DIR: str = "./paddle_models"

    # CAPTCHA
    CAPTCHA_CONFIDENCE_THRESHOLD: float = (
        0.65  # 65% confidence threshold (research-backed)
    )
    CAPTCHA_MAX_ATTEMPTS: int = 3
    CAPTCHA_CHARACTER_LENGTH: int = 6

    # CAPTCHA Preprocessing (Phase 1 & 2 settings)
    CAPTCHA_UPSCALE_TARGET_HEIGHT: int = 300  # POC-proven optimal height
    CAPTCHA_UPSCALE_MAX_FACTOR: int = 6  # Cap upscaling at 6x
    CAPTCHA_AUTO_INVERT_THRESHOLD: float = (
        0.7  # 70% dark pixel ratio triggers inversion
    )
    CAPTCHA_EDGE_PROTECTION_WIDTH: int = 30  # Protect 30px on each edge
    CAPTCHA_MEDIAN_BLUR_KERNEL: int = 3  # 3x3 kernel for denoising
    CAPTCHA_MORPHOLOGY_KERNEL: int = 2  # 2x2 kernel for morphological ops
    CAPTCHA_ENABLE_MULTI_STRATEGY: bool = True  # Enable Phase 2 multi-strategy fallback
    CAPTCHA_ENABLE_DEBUG_IMAGES: bool = True  # Save debug images for troubleshooting

    # Gmail IMAP
    GMAIL_IMAP_HOST: str = "imap.gmail.com"
    GMAIL_IMAP_PORT: int = 993
    GMAIL_ACCOUNT: str = ""  # Required
    GMAIL_APP_PASSWORD: str = ""  # Required
    OTP_TIMEOUT_SECONDS: int = 90
    OTP_POLL_INTERVAL: int = 5

    # Default credentials for registration
    # Note: DEFAULT_PASSWORD is deprecated - passwords are now generated securely
    # per consumer using generate_secure_password() in src/utils/login_name.py
    DEFAULT_MOBILE_NUMBER: str = (
        ""  # Mobile number for registration (should be set in env)
    )

    # Logging
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: str = "json"  # "json" or "text"

    # Security
    API_KEY_HEADER: str = "X-API-Key"
    SECRET_KEY: str = ""

    # OpenTelemetry (Distributed Tracing)
    OTEL_ENABLED: bool = False  # Enable OpenTelemetry tracing
    OTEL_EXPORTER_OTLP_ENDPOINT: str = ""  # OTLP endpoint (e.g., http://localhost:4317)
    OTEL_EXPORTER_OTLP_INSECURE: bool = True  # Use insecure connection (for local dev)

    # Worker
    WORKER_ID: str = ""  # Unique worker identifier (e.g., hostname-uuid)
    WORKER_POLL_INTERVAL: int = 5  # Seconds between queue polls
    WORKER_STUCK_JOB_TIMEOUT: int = 15  # Minutes before job is considered stuck

    # MSEDCL Portal
    MSEDCL_LOGIN_URL: str = "https://www.mahadiscom.in/wss/portal/Login"
    MSEDCL_REGISTRATION_URL: str = "https://www.mahadiscom.in/wss/portal/Registration"
    MSEDCL_OTP_SENDER_DOMAIN: str = "msedcl"

    # Login Configuration
    LOGIN_MAX_CAPTCHA_RETRIES: int = 3
    LOGIN_MAX_OTP_RETRIES: int = 3  # Max OTP submission retries on invalid OTP dialog
    LOGIN_MAX_WORKFLOW_RETRIES: int = 2
    LOGIN_ACCOUNT_LOCK_THRESHOLD: int = 5  # Max failed attempts before lock
    LOGIN_ACCOUNT_LOCK_DURATION_MINUTES: int = 30  # Lock duration

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


def get_settings() -> Settings:
    """Get application settings"""
    return Settings()


settings = get_settings()
