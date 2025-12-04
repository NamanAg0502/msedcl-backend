"""CAPTCHA solving using PaddleOCR with preprocessing"""

import io
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Awaitable, Callable

import numpy as np
import structlog
from PIL import Image
from playwright.async_api import Page

from src.core.config import Settings
from src.utils.exceptions import CAPTCHAException

logger = structlog.get_logger()

# Try to import opencv for advanced denoising, but make it optional
try:
    import cv2

    HAS_OPENCV = True
except ImportError:
    HAS_OPENCV = False
    logger.warning("OpenCV not available, using basic denoising")

# Try to import PaddleOCR
try:
    from paddleocr import PaddleOCR

    HAS_PADDLEOCR = True
except ImportError:
    HAS_PADDLEOCR = False
    logger.warning("PaddleOCR not available")


# ============================================================================
# Image Processing Utilities
# ============================================================================


def decode_image(image_bytes: bytes) -> np.ndarray:
    """Decode image bytes to numpy array (BGR)"""
    try:
        image = Image.open(io.BytesIO(image_bytes))
        # Convert to RGB if needed
        if image.mode != "RGB":
            image = image.convert("RGB")
        # Convert to numpy array (RGB format)
        img_array = np.array(image)
        return img_array
    except Exception as e:
        raise CAPTCHAException(f"Failed to decode image: {str(e)}")


def to_grayscale(image: np.ndarray) -> np.ndarray:
    """Convert RGB/BGR to grayscale"""
    if len(image.shape) == 2:
        # Already grayscale
        return image
    elif len(image.shape) == 3:
        # Convert RGB to grayscale using standard weights
        # Using PIL's conversion formula: 0.299*R + 0.587*G + 0.114*B
        if image.shape[2] == 3:
            gray = (
                0.299 * image[:, :, 0] + 0.587 * image[:, :, 1] + 0.114 * image[:, :, 2]
            )
            return gray.astype(np.uint8)
    return image


def apply_threshold(
    image: np.ndarray, threshold: int = 127, max_value: int = 255
) -> np.ndarray:
    """Apply binary threshold"""
    # Ensure image is grayscale
    if len(image.shape) == 3:
        image = to_grayscale(image)

    # Apply threshold
    if HAS_OPENCV:
        _, binary = cv2.threshold(image, threshold, max_value, cv2.THRESH_BINARY)
    else:
        # Use numpy for thresholding
        binary = np.where(image >= threshold, max_value, 0).astype(np.uint8)
    return binary


def remove_noise(image: np.ndarray, kernel_size: int = 2) -> np.ndarray:
    """Remove small noise using morphological opening"""
    if not HAS_OPENCV:
        # Without opencv, return image as-is
        # Basic noise removal could be implemented with numpy, but it's complex
        # For now, skip advanced denoising if opencv is not available
        return image

    # Use morphological opening to remove small noise
    kernel = np.ones((kernel_size, kernel_size), np.uint8)
    denoised = cv2.morphologyEx(image, cv2.MORPH_OPEN, kernel)
    return denoised


def encode_image(image: np.ndarray) -> bytes:
    """Encode numpy array back to PNG bytes"""
    try:
        # Ensure image is in correct format
        if len(image.shape) == 2:
            # Grayscale
            pil_image = Image.fromarray(image, mode="L")
        elif len(image.shape) == 3:
            # Color
            pil_image = Image.fromarray(image, mode="RGB")
        else:
            raise CAPTCHAException("Invalid image shape")

        # Save to bytes
        buffer = io.BytesIO()
        pil_image.save(buffer, format="PNG")
        return buffer.getvalue()
    except Exception as e:
        raise CAPTCHAException(f"Failed to encode image: {str(e)}")


# ============================================================================
# CAPTCHA Solver
# ============================================================================


class CaptchaSolver:
    """
    CAPTCHA solver using PaddleOCR.

    Preprocessing: grayscale -> threshold -> denoise
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.confidence_threshold = settings.CAPTCHA_CONFIDENCE_THRESHOLD
        self.ocr: PaddleOCR | None = None
        self.log = structlog.get_logger(__name__)
        self.executor = ThreadPoolExecutor(max_workers=1)

    async def initialize(self) -> None:
        """
        Initialize PaddleOCR.

        Run in thread pool to avoid blocking.
        Config:
        - use_angle_cls=False (no rotation)
        - lang='en'
        - use_gpu=False
        - show_log=False
        """
        if not HAS_PADDLEOCR:
            raise CAPTCHAException("PaddleOCR is not installed")

        try:
            self.log.info("Initializing PaddleOCR for CAPTCHA solving")

            # Run initialization in thread pool to avoid blocking
            loop = None
            try:
                import asyncio

                loop = asyncio.get_event_loop()
            except RuntimeError:
                pass

            def _init_ocr():
                return PaddleOCR(
                    use_angle_cls=False,  # No rotation for CAPTCHA
                    lang="en",
                    use_gpu=False,
                    show_log=False,
                    model_storage_directory=self.settings.PADDLE_OCR_MODEL_DIR,
                )

            if loop:
                self.ocr = await loop.run_in_executor(self.executor, _init_ocr)
            else:
                # Fallback to sync if no event loop
                self.ocr = _init_ocr()

            self.log.info("PaddleOCR initialized successfully")

        except Exception as e:
            self.log.error(
                "Failed to initialize PaddleOCR", error=str(e), exc_info=True
            )
            raise CAPTCHAException(f"Failed to initialize PaddleOCR: {str(e)}")

    async def solve(self, image_bytes: bytes) -> tuple[str, float]:
        """
        Solve CAPTCHA image.

        Returns: (text, confidence)

        Steps:
        1. Preprocess image
        2. Run OCR
        3. Post-process text (lowercase, clean)
        4. Calculate confidence
        """
        try:
            self.log.debug("Solving CAPTCHA")

            # Step 1: Preprocess
            preprocessed = self.preprocess(image_bytes)

            # Step 2: Run OCR in thread pool
            if not self.ocr:
                raise CAPTCHAException("OCR not initialized. Call initialize() first.")

            loop = None
            try:
                import asyncio

                loop = asyncio.get_event_loop()
            except RuntimeError:
                pass

            def _run_ocr():
                result = self.ocr.ocr(preprocessed, cls=False)
                return result

            if loop:
                ocr_result = await loop.run_in_executor(self.executor, _run_ocr)
            else:
                ocr_result = _run_ocr()

            # Step 3: Extract text and confidence
            raw_text = ""
            confidences = []

            if ocr_result and ocr_result[0]:
                for line in ocr_result[0]:
                    if line and len(line) > 1:
                        # PaddleOCR structure: line[1] is (text, confidence)
                        text = line[1][0]
                        confidence = line[1][1]
                        raw_text += text
                        confidences.append(confidence)

            # Step 4: Post-process
            cleaned_text = self.postprocess(raw_text)

            # Calculate average confidence
            avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

            self.log.debug(
                "CAPTCHA solved",
                raw_text=raw_text,
                cleaned_text=cleaned_text,
                confidence=avg_confidence,
            )

            return cleaned_text, avg_confidence

        except Exception as e:
            self.log.error("Error solving CAPTCHA", error=str(e), exc_info=True)
            raise CAPTCHAException(f"Failed to solve CAPTCHA: {str(e)}")

    def preprocess(self, image_bytes: bytes) -> np.ndarray:
        """
        Preprocess CAPTCHA image.

        Pipeline:
        1. Decode image bytes to numpy array
        2. Convert to grayscale
        3. Apply binary threshold (threshold=127, max=255)
        4. Optional: morphological operations if needed

        Returns: preprocessed image as numpy array
        """
        try:
            self.log.debug("Preprocessing CAPTCHA image")

            # Step 1: Decode
            image = decode_image(image_bytes)

            # Step 2: Convert to grayscale
            gray = to_grayscale(image)
            self.log.debug("Converted to grayscale", shape=gray.shape)

            # Step 3: Apply threshold
            binary = apply_threshold(gray, threshold=127, max_value=255)
            self.log.debug("Applied binary threshold")

            # Step 4: Remove noise (optional, only if opencv available)
            if HAS_OPENCV:
                denoised = remove_noise(binary, kernel_size=2)
                self.log.debug("Applied noise removal")
            else:
                denoised = binary
                self.log.debug("Skipped noise removal (OpenCV not available)")

            # Save preprocessed image in debug mode
            if self.settings.DEBUG:
                try:
                    temp_dir = Path(tempfile.gettempdir())
                    debug_path = temp_dir / f"captcha_preprocessed_{id(self)}.png"
                    encoded = encode_image(denoised)
                    with open(debug_path, "wb") as f:
                        f.write(encoded)
                    self.log.debug("Saved preprocessed image", path=str(debug_path))
                except Exception as e:
                    self.log.warning("Failed to save debug image", error=str(e))

            return denoised

        except Exception as e:
            self.log.error("Error preprocessing image", error=str(e), exc_info=True)
            raise CAPTCHAException(f"Failed to preprocess image: {str(e)}")

    def postprocess(self, raw_text: str) -> str:
        """
        Clean OCR output.

        Steps:
        1. Convert to lowercase
        2. Remove spaces and special characters
        3. Fix common OCR mistakes:
           - 'l' at start/end might be '1'
           - 'o' might be '0'
           - 's' might be '5'
           - 'z' might be '2'
        4. Ensure exactly 6 characters (pad or truncate)

        Returns: cleaned 6-character string
        """
        try:
            self.log.debug("Postprocessing CAPTCHA text", raw_text=raw_text)

            # Step 1: Convert to lowercase
            text = raw_text.lower()

            # Step 2: Remove spaces and special characters, keep only alphanumeric
            text = "".join(c for c in text if c.isalnum())

            # Step 3: Fix common OCR mistakes
            # These are heuristic fixes based on common confusions
            if len(text) > 0:
                # Fix 'l' at start/end (often confused with '1')
                if text[0] == "l":
                    text = "1" + text[1:]
                if len(text) > 1 and text[-1] == "l":
                    text = text[:-1] + "1"

                # Fix 'o' in middle (often confused with '0')
                # But be careful - 'o' can be valid, so only fix if context suggests
                # For now, we'll be conservative and not auto-fix 'o'

                # Fix 's' (often confused with '5')
                # Only fix if it looks like it could be a number
                # For now, keep 's' as is since it's valid

                # Fix 'z' (often confused with '2')
                # Similar to 's', keep as is

            # Step 4: Ensure exactly 6 characters
            target_length = self.settings.CAPTCHA_CHARACTER_LENGTH

            if len(text) < target_length:
                # Pad with random alphanumeric (or repeat last char)
                # Actually, better to pad with '0' or repeat pattern
                padding = "0" * (target_length - len(text))
                text = text + padding
                self.log.warning(
                    "CAPTCHA text too short, padded",
                    original=raw_text,
                    padded=text,
                )
            elif len(text) > target_length:
                # Truncate to first 6 characters
                text = text[:target_length]
                self.log.warning(
                    "CAPTCHA text too long, truncated",
                    original=raw_text,
                    truncated=text,
                )

            self.log.debug("Postprocessed text", cleaned=text)
            return text

        except Exception as e:
            self.log.error("Error postprocessing text", error=str(e), exc_info=True)
            # Return a default value on error
            return "0" * self.settings.CAPTCHA_CHARACTER_LENGTH

    async def solve_with_validation(
        self,
        image_bytes: bytes,
        validator: Callable[[str], Awaitable[bool]] | None = None,
    ) -> str:
        """
        Solve with optional validation callback.

        If validator provided, call it to check if solution is correct.
        Used for: submit CAPTCHA, check if accepted, retry if not.
        """
        max_attempts = self.settings.CAPTCHA_MAX_ATTEMPTS
        attempt = 0

        while attempt < max_attempts:
            try:
                self.log.debug("Solving CAPTCHA with validation", attempt=attempt + 1)

                text, confidence = await self.solve(image_bytes)

                # Check confidence threshold
                if confidence < self.confidence_threshold:
                    self.log.warning(
                        "Low confidence CAPTCHA solution",
                        text=text,
                        confidence=confidence,
                        threshold=self.confidence_threshold,
                    )

                # If validator provided, check if solution is correct
                if validator:
                    is_valid = await validator(text)
                    if is_valid:
                        self.log.info(
                            "CAPTCHA solution validated",
                            text=text,
                            confidence=confidence,
                        )
                        return text
                    else:
                        self.log.warning(
                            "CAPTCHA solution rejected by validator",
                            text=text,
                            attempt=attempt + 1,
                        )
                        attempt += 1
                        # TODO: Get new CAPTCHA image if validation fails
                        # This would be handled by the calling code
                        continue
                else:
                    # No validator, return solution
                    return text

            except CAPTCHAException:
                raise
            except Exception as e:
                attempt += 1
                if attempt >= max_attempts:
                    self.log.error(
                        "Failed to solve CAPTCHA after retries",
                        attempts=attempt,
                        error=str(e),
                    )
                    raise CAPTCHAException(
                        f"Failed to solve CAPTCHA after {attempt} attempts: {str(e)}"
                    )
                self.log.warning(
                    "Error solving CAPTCHA, retrying",
                    attempt=attempt,
                    error=str(e),
                )

        raise CAPTCHAException(f"Failed to solve CAPTCHA after {max_attempts} attempts")


# ============================================================================
# CAPTCHA Extractor
# ============================================================================


class CaptchaExtractor:
    """
    Extract CAPTCHA image from page.

    Handles different CAPTCHA presentation methods.
    """

    @staticmethod
    async def extract_from_page(page: Page, selector: str) -> bytes:
        """
        Extract CAPTCHA image bytes from page.

        Methods (try in order):
        1. Direct img src download
        2. Canvas screenshot
        3. Element screenshot

        Returns: image bytes (PNG format)
        """
        log = structlog.get_logger(__name__)

        try:
            log.debug("Extracting CAPTCHA from page", selector=selector)

            # Try method 1: Extract from <img> element
            try:
                image_bytes = await CaptchaExtractor.extract_from_img(page, selector)
                if image_bytes:
                    log.debug("Extracted CAPTCHA from img element")
                    return image_bytes
            except Exception as e:
                log.debug("Failed to extract from img", error=str(e))

            # Try method 2: Extract from <canvas> element
            try:
                image_bytes = await CaptchaExtractor.extract_from_canvas(page, selector)
                if image_bytes:
                    log.debug("Extracted CAPTCHA from canvas element")
                    return image_bytes
            except Exception as e:
                log.debug("Failed to extract from canvas", error=str(e))

            # Fallback: Screenshot the element
            log.debug("Using fallback: element screenshot")
            return await CaptchaExtractor.screenshot_element(page, selector)

        except Exception as e:
            log.error("Failed to extract CAPTCHA", selector=selector, error=str(e))
            raise CAPTCHAException(f"Failed to extract CAPTCHA: {str(e)}")

    @staticmethod
    async def extract_from_img(page: Page, selector: str) -> bytes:
        """Extract from <img> element"""
        try:
            element = await page.query_selector(selector)
            if not element:
                raise CAPTCHAException(f"Element not found: {selector}")

            # Get src attribute
            src = await element.get_attribute("src")

            if not src:
                raise CAPTCHAException("No src attribute found")

            # Handle data URLs
            if src.startswith("data:image"):
                # Extract base64 data
                import base64

                header, data = src.split(",", 1)
                image_bytes = base64.b64decode(data)
                return image_bytes

            # Handle regular URLs
            if src.startswith("http://") or src.startswith("https://"):
                # Full URL
                url = src
            elif src.startswith("/"):
                # Relative URL, get base URL from page
                base_url = page.url.rsplit("/", 1)[0]
                url = f"{base_url}{src}"
            else:
                # Relative path
                base_url = page.url.rsplit("/", 1)[0]
                url = f"{base_url}/{src}"

            # Download image
            response = await page.request.get(url)
            if response.status != 200:
                raise CAPTCHAException(f"Failed to download image: {response.status}")

            return await response.body()

        except Exception as e:
            raise CAPTCHAException(f"Failed to extract from img: {str(e)}")

    @staticmethod
    async def extract_from_canvas(page: Page, selector: str) -> bytes:
        """Extract from <canvas> element"""
        try:
            element = await page.query_selector(selector)
            if not element:
                raise CAPTCHAException(f"Element not found: {selector}")

            # Get canvas data as base64
            canvas_data = await page.evaluate(
                """
                (selector) => {
                    const canvas = document.querySelector(selector);
                    if (!canvas || canvas.tagName !== 'CANVAS') {
                        return null;
                    }
                    return canvas.toDataURL('image/png');
                }
                """,
                selector,
            )

            if not canvas_data:
                raise CAPTCHAException("Failed to extract canvas data")

            # Decode base64
            import base64

            header, data = canvas_data.split(",", 1)
            image_bytes = base64.b64decode(data)
            return image_bytes

        except Exception as e:
            raise CAPTCHAException(f"Failed to extract from canvas: {str(e)}")

    @staticmethod
    async def screenshot_element(page: Page, selector: str) -> bytes:
        """Fallback: screenshot the element"""
        try:
            element = await page.query_selector(selector)
            if not element:
                raise CAPTCHAException(f"Element not found: {selector}")

            # Take screenshot of element
            screenshot_bytes = await element.screenshot()
            return screenshot_bytes

        except Exception as e:
            raise CAPTCHAException(f"Failed to screenshot element: {str(e)}")
