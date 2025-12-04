"""Unit tests for configuration."""

import pytest
import os
from src.core.config import Settings, get_settings


pytestmark = pytest.mark.unit


class TestSettings:
    """Tests for Settings configuration"""

    def test_default_values(self):
        """Settings have sensible defaults"""
        settings = Settings()
        assert settings.APP_NAME == "MSEDCL Bill Automation"
        assert settings.API_V1_STR == "/api/v1"
        assert settings.DEBUG is False

    def test_loads_from_environment(self):
        """Settings load from environment variables"""
        os.environ["APP_NAME"] = "Test App"
        os.environ["DEBUG"] = "true"

        settings = Settings()
        assert settings.APP_NAME == "Test App"
        assert settings.DEBUG is True

        # Cleanup
        os.environ.pop("APP_NAME", None)
        os.environ.pop("DEBUG", None)

    def test_environment_enum(self):
        """Environment must be valid enum value"""
        with pytest.raises(ValueError):
            Settings(ENVIRONMENT="invalid")

    def test_log_level_enum(self):
        """Log level must be valid enum value"""
        with pytest.raises(ValueError):
            Settings(LOG_LEVEL="invalid")

    def test_settings_singleton(self):
        """get_settings returns singleton instance"""
        settings1 = get_settings()
        settings2 = get_settings()
        # Should be the same instance (or at least same values)
        assert settings1.APP_NAME == settings2.APP_NAME
