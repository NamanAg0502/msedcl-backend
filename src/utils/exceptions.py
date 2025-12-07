"""Custom exceptions"""


class MSEDCLException(Exception):
    """Base exception for MSEDCL automation"""

    def __init__(self, message: str, error_code: str = ""):
        super().__init__(message)
        self.message = message
        self.error_code = error_code if error_code else self._get_error_code()

    def _get_error_code(self) -> str:
        """Get error code from exception class name"""
        class_name = self.__class__.__name__
        if "NotFound" in class_name:
            return "NOT_FOUND"
        elif "Duplicate" in class_name:
            return "DUPLICATE"
        elif "Validation" in class_name:
            return "VALIDATION_ERROR"
        elif "Database" in class_name:
            return "DATABASE_ERROR"
        elif "Storage" in class_name:
            return "STORAGE_ERROR"
        else:
            return "UNKNOWN_ERROR"

    def __str__(self) -> str:
        return self.message


# Alias for compatibility
MSEDCLBaseException = MSEDCLException


class BrowserAutomationException(MSEDCLException):
    """Exception during browser automation"""

    pass


class OCRException(MSEDCLException):
    """Exception during OCR processing"""

    pass


class CAPTCHAException(MSEDCLException):
    """Exception during CAPTCHA solving"""

    pass


class OTPError(MSEDCLException):
    """Exception during OTP fetching"""

    pass


class RegistrationException(MSEDCLException):
    """Exception during registration attempt"""

    pass


class LoginException(MSEDCLException):
    """Exception during login attempt"""

    pass


class BillDownloadException(MSEDCLException):
    """Exception during bill download"""

    pass


class StorageException(MSEDCLException):
    """Exception during storage operation"""

    pass


class ConsumerNotFoundError(MSEDCLException):
    """Consumer not found in database"""

    pass


class BillNotFoundError(MSEDCLException):
    """Bill not found in database"""

    pass


class DuplicateConsumerError(MSEDCLException):
    """Consumer with this number already exists"""

    pass


class DuplicateBillError(MSEDCLException):
    """Bill with this number already exists"""

    pass


class JobNotFoundError(MSEDCLException):
    """Job not found in database"""

    pass


class DatabaseError(MSEDCLException):
    """Database operation failed"""

    pass


class ValidationError(MSEDCLException):
    """Data validation error"""

    pass
