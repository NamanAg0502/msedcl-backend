"""OCR functionality using PaddleOCR"""

import io
from typing import Optional

import numpy as np
from PIL import Image
from paddleocr import PaddleOCR

from src.core.config import settings
from src.core.logging import get_logger
from src.utils.exceptions import OCRException, CAPTCHAException

logger = get_logger(__name__)


class OCRService:
    """OCR service for text extraction and CAPTCHA solving"""

    def __init__(self, use_angle_cls: bool = True, lang: list = None):
        """Initialize PaddleOCR

        Args:
            use_angle_cls: Enable angle classification
            lang: List of languages (default from settings)
        """
        if lang is None:
            lang = settings.PADDLE_OCR_LANG

        try:
            self.ocr = PaddleOCR(
                use_angle_cls=use_angle_cls,
                lang=lang,
                show_log=False,
                model_storage_directory=settings.PADDLE_OCR_MODEL_DIR,
                use_gpu=settings.PADDLE_OCR_USE_GPU,
            )
            logger.info(f"OCR service initialized with languages: {lang}")
        except Exception as e:
            logger.error(f"Failed to initialize OCR: {str(e)}")
            raise OCRException(f"Failed to initialize OCR: {str(e)}")

    def extract_text(self, image_path: str) -> str:
        """Extract text from image file"""
        try:
            result = self.ocr.ocr(image_path, cls=True)
            text = ""
            if result and result[0]:
                for line in result[0]:
                    if line and len(line) > 1:
                        text += line[1][0] + " "
            return text.strip()
        except Exception as e:
            logger.error(f"Error extracting text from {image_path}: {str(e)}")
            raise OCRException(f"Failed to extract text: {str(e)}")

    def extract_text_from_bytes(self, image_bytes: bytes) -> str:
        """Extract text from image bytes"""
        try:
            # Convert bytes to PIL Image
            image = Image.open(io.BytesIO(image_bytes))
            # Convert to numpy array
            img_array = np.array(image)

            result = self.ocr.ocr(img_array, cls=True)
            text = ""
            if result and result[0]:
                for line in result[0]:
                    if line and len(line) > 1:
                        text += line[1][0] + " "
            return text.strip()
        except Exception as e:
            logger.error(f"Error extracting text from bytes: {str(e)}")
            raise OCRException(f"Failed to extract text from bytes: {str(e)}")

    def solve_captcha(self, image_path: str) -> Optional[str]:
        """Solve CAPTCHA from image file

        Returns:
            CAPTCHA text or None if solving failed
        """
        try:
            text = self.extract_text(image_path)
            # Clean and filter CAPTCHA text (usually alphanumeric, 4-6 chars)
            cleaned = "".join(c for c in text if c.isalnum())
            if len(cleaned) >= 4:
                captcha_text = cleaned[:6]  # Return first 6 alphanumeric characters
                logger.debug(f"CAPTCHA solved: {captcha_text}")
                return captcha_text
            logger.warning(f"CAPTCHA text too short: {cleaned}")
            return None
        except Exception as e:
            logger.error(f"Error solving CAPTCHA: {str(e)}")
            raise CAPTCHAException(f"Failed to solve CAPTCHA: {str(e)}")

    def solve_captcha_from_bytes(self, image_bytes: bytes) -> Optional[str]:
        """Solve CAPTCHA from image bytes"""
        try:
            text = self.extract_text_from_bytes(image_bytes)
            cleaned = "".join(c for c in text if c.isalnum())
            if len(cleaned) >= 4:
                captcha_text = cleaned[:6]
                logger.debug(f"CAPTCHA solved: {captcha_text}")
                return captcha_text
            logger.warning(f"CAPTCHA text too short: {cleaned}")
            return None
        except Exception as e:
            logger.error(f"Error solving CAPTCHA from bytes: {str(e)}")
            raise CAPTCHAException(f"Failed to solve CAPTCHA: {str(e)}")


def get_ocr_service() -> OCRService:
    """Get OCR service instance"""
    return OCRService()


