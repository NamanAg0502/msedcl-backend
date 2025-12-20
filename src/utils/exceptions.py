"""Custom exceptions for MSEDCL automation.

Each exception has:
- error_code: Unique code for classification
- is_permanent: Whether the error is permanent (no retry)
- error_type: Category for logging/monitoring (transient, session, credential, portal, system)
"""

from typing import ClassVar


class MSEDCLException(Exception):
    """Base exception for MSEDCL automation"""

    # Default classification for base exception
    default_error_code: ClassVar[str] = "UNKNOWN_ERROR"
    default_is_permanent: ClassVar[bool] = False
    default_error_type: ClassVar[str] = "system"

    def __init__(self, message: str, error_code: str = ""):
        super().__init__(message)
        self.message = message
        self._error_code = error_code

    @property
    def error_code(self) -> str:
        return self._error_code or self.default_error_code

    @property
    def is_permanent(self) -> bool:
        return self.default_is_permanent

    @property
    def error_type(self) -> str:
        return self.default_error_type

    def __str__(self) -> str:
        return self.message


# Alias for compatibility
MSEDCLBaseException = MSEDCLException


# =============================================================================
# Transient Errors (Retryable)
# =============================================================================


class BrowserAutomationException(MSEDCLException):
    """Exception during browser automation"""

    default_error_code = "BROWSER_ERROR"
    default_is_permanent = False
    default_error_type = "transient"


class OCRException(MSEDCLException):
    """Exception during OCR processing"""

    default_error_code = "OCR_ERROR"
    default_is_permanent = False
    default_error_type = "transient"


class CAPTCHAException(MSEDCLException):
    """Exception during CAPTCHA solving"""

    default_error_code = "CAPTCHA_FAILED"
    default_is_permanent = False
    default_error_type = "transient"


class OTPError(MSEDCLException):
    """Exception during OTP fetching"""

    default_error_code = "OTP_FAILED"
    default_is_permanent = False
    default_error_type = "transient"


class TimeoutException(MSEDCLException):
    """Operation timed out"""

    default_error_code = "TIMEOUT"
    default_is_permanent = False
    default_error_type = "transient"


class PortalException(MSEDCLException):
    """MSEDCL portal error (maintenance, slow, etc.)"""

    default_error_code = "PORTAL_ERROR"
    default_is_permanent = False
    default_error_type = "portal"


# =============================================================================
# Session Errors (Retryable with fresh session)
# =============================================================================


class SessionExpiredException(MSEDCLException):
    """Session has expired"""

    default_error_code = "SESSION_EXPIRED"
    default_is_permanent = False
    default_error_type = "session"


class SessionException(MSEDCLException):
    """Generic session error"""

    default_error_code = "SESSION_ERROR"
    default_is_permanent = False
    default_error_type = "session"


# =============================================================================
# Credential Errors (Permanent - require manual intervention)
# =============================================================================


class CredentialException(MSEDCLException):
    """Invalid credentials"""

    default_error_code = "INVALID_CREDENTIALS"
    default_is_permanent = True
    default_error_type = "credential"


class LoginException(MSEDCLException):
    """Exception during login attempt"""

    default_error_code = "LOGIN_FAILED"
    default_is_permanent = False  # Could be transient (CAPTCHA fail) or permanent
    default_error_type = "credential"


class RegistrationException(MSEDCLException):
    """Exception during registration attempt"""

    default_error_code = "REGISTRATION_FAILED"
    default_is_permanent = False
    default_error_type = "credential"


# =============================================================================
# Storage/System Errors
# =============================================================================


class StorageException(MSEDCLException):
    """Exception during storage operation"""

    default_error_code = "STORAGE_ERROR"
    default_is_permanent = False
    default_error_type = "system"


class BillDownloadException(MSEDCLException):
    """Exception during bill download"""

    default_error_code = "BILL_DOWNLOAD_ERROR"
    default_is_permanent = False
    default_error_type = "system"


class ParsingException(MSEDCLException):
    """Exception during PDF parsing"""

    default_error_code = "PARSING_ERROR"
    default_is_permanent = False
    default_error_type = "system"


class DatabaseError(MSEDCLException):
    """Database operation failed"""

    default_error_code = "DATABASE_ERROR"
    default_is_permanent = False
    default_error_type = "system"


class ValidationError(MSEDCLException):
    """Data validation error"""

    default_error_code = "VALIDATION_ERROR"
    default_is_permanent = True
    default_error_type = "system"


# =============================================================================
# Not Found Errors (Permanent)
# =============================================================================


class ConsumerNotFoundError(MSEDCLException):
    """Consumer not found in database"""

    default_error_code = "CONSUMER_NOT_FOUND"
    default_is_permanent = True
    default_error_type = "system"


class BillNotFoundError(MSEDCLException):
    """Bill not found in database"""

    default_error_code = "BILL_NOT_FOUND"
    default_is_permanent = True
    default_error_type = "system"


class JobNotFoundError(MSEDCLException):
    """Job not found in database"""

    default_error_code = "JOB_NOT_FOUND"
    default_is_permanent = True
    default_error_type = "system"


# =============================================================================
# Duplicate Errors (Permanent)
# =============================================================================


class DuplicateConsumerError(MSEDCLException):
    """Consumer with this number already exists"""

    default_error_code = "DUPLICATE_CONSUMER"
    default_is_permanent = True
    default_error_type = "system"


class DuplicateBillError(MSEDCLException):
    """Bill with this number already exists"""

    default_error_code = "DUPLICATE_BILL"
    default_is_permanent = True
    default_error_type = "system"
