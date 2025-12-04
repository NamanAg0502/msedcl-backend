"""Encryption service for sensitive data"""

from cryptography.fernet import Fernet
from functools import lru_cache

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)


class EncryptionService:
    """Handle encryption/decryption of sensitive data"""

    def __init__(self):
        """Initialize encryption service"""
        # In production, derive key from SECRET_KEY using PBKDF2
        # For now, use a fixed key from settings
        if not settings.SECRET_KEY:
            logger.warning("SECRET_KEY not set, encryption disabled")
            self.cipher = None
        else:
            # Create a key from the secret (simplified - use proper derivation in production)
            key = settings.SECRET_KEY.encode()
            # Ensure key is 32 bytes
            if len(key) < 32:
                key = (key * (32 // len(key) + 1))[:32]
            # Base64 encode for Fernet
            import base64
            key_b64 = base64.urlsafe_b64encode(key)
            self.cipher = Fernet(key_b64)

    def encrypt(self, data: str) -> str:
        """Encrypt string data"""
        if not self.cipher:
            logger.warning("Encryption not available, returning plaintext")
            return data

        try:
            encrypted = self.cipher.encrypt(data.encode())
            return encrypted.decode()
        except Exception as e:
            logger.error(f"Encryption failed: {str(e)}")
            raise

    def decrypt(self, encrypted_data: str) -> str:
        """Decrypt string data"""
        if not self.cipher:
            logger.warning("Decryption not available, returning as-is")
            return encrypted_data

        try:
            decrypted = self.cipher.decrypt(encrypted_data.encode())
            return decrypted.decode()
        except Exception as e:
            logger.error(f"Decryption failed: {str(e)}")
            raise


@lru_cache(maxsize=1)
def get_encryption_service() -> EncryptionService:
    """Get encryption service instance (cached)"""
    return EncryptionService()
