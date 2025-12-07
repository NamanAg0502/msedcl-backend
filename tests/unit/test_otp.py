"""Unit tests for OTP extraction."""

import pytest
from src.automation.otp import OTPEmailParser


pytestmark = pytest.mark.unit


class TestOTPEmailParser:
    """Tests for OTP email parser"""

    def test_find_otp_in_text_simple(self):
        """Extract OTP from email text content"""
        email_text = "Your OTP is 123456. Valid for 5 minutes."
        otp = OTPEmailParser.find_otp_in_text(email_text)
        assert otp == "123456"

    def test_find_otp_various_formats(self):
        """Extract OTP from various text formats"""
        test_cases = [
            ("OTP: 123456", "123456"),
            ("Your OTP is 987654", "987654"),
            ("123456", "123456"),  # Just the number
        ]

        for text, expected in test_cases:
            result = OTPEmailParser.find_otp_in_text(text)
            assert result == expected

    def test_find_otp_handles_multiple_numbers(self):
        """Extract OTP when multiple numbers present"""
        email_text = "Your account has 5 failed attempts. OTP: 123456"
        otp = OTPEmailParser.find_otp_in_text(email_text)
        # Should extract the 6-digit OTP, not the 5
        assert otp == "123456"

    def test_validate_otp_valid(self):
        """Validate valid OTP format"""
        assert OTPEmailParser.validate_otp("123456") is True
        assert OTPEmailParser.validate_otp("000000") is True

    def test_validate_otp_invalid_length(self):
        """Validate OTP rejects wrong length"""
        assert OTPEmailParser.validate_otp("123") is False  # Too short (< 4)
        assert OTPEmailParser.validate_otp("12345678") is False  # Too long (> 7)

    def test_validate_otp_invalid_chars(self):
        """Validate OTP rejects non-numeric"""
        assert OTPEmailParser.validate_otp("abc123") is False
        assert OTPEmailParser.validate_otp("") is False
        assert OTPEmailParser.validate_otp(None) is False

    def test_parse_html_body(self):
        """Parse HTML email body to text"""
        html = "<html><body><p>Your OTP is <strong>123456</strong></p></body></html>"
        text = OTPEmailParser.parse_html_body(html)
        assert "123456" in text
        assert "<html>" not in text  # HTML tags removed
