"""CAPTCHA solving using PaddleOCR with preprocessing.

This module uses the Strategy pattern for preprocessing pipelines.
See captcha_strategies.py for available strategies.
"""

import io
from concurrent.futures import ThreadPoolExecutor
from typing import Awaitable, Callable, List, Optional

import numpy as np
import structlog
from PIL import Image
from playwright.async_api import Page

from src.automation.captcha_strategies import (
    PreprocessingStrategy,
    get_default_registry,
    to_grayscale,
)
from src.core.config import Settings
from src.core.constants import CaptchaConstants
from src.utils.captcha_storage import CaptchaStorage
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
    """Decode image bytes to numpy array (RGB format for PaddleOCR)

    Handles canvas CAPTCHAs with transparent backgrounds by adding white background.
    """
    try:
        image = Image.open(io.BytesIO(image_bytes))

        # Check if image has transparency (alpha channel)
        if image.mode in ("RGBA", "LA", "P"):
            logger.debug(
                f"Image has transparency (mode: {image.mode}), adding white background"
            )

            # Create white background
            if image.mode == "P":
                # Convert palette images to RGBA first
                image = image.convert("RGBA")

            # Create white background with same size
            background = Image.new("RGB", image.size, (255, 255, 255))

            # Paste image onto white background using alpha channel as mask
            if image.mode == "RGBA":
                background.paste(
                    image, mask=image.split()[3]
                )  # Use alpha channel as mask
            elif image.mode == "LA":
                background.paste(
                    image.convert("RGB"), mask=image.split()[1]
                )  # Use alpha channel
            else:
                background.paste(image.convert("RGB"))

            image = background
        else:
            # No transparency, just convert to RGB
            image = image.convert("RGB")

        # Convert to numpy array (RGB format)
        img_array = np.array(image)
        logger.debug(f"Decoded image: shape={img_array.shape}, mode=RGB")
        return img_array
    except Exception as e:
        raise CAPTCHAException(f"Failed to decode image: {str(e)}")


def encode_image(image: np.ndarray, add_padding: bool = False) -> bytes:
    """Encode numpy array back to PNG bytes

    Args:
        image: Image as numpy array
        add_padding: If True, add horizontal padding to center the image
    """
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

        # Add padding to center the image if requested
        if add_padding:
            original_width, original_height = pil_image.size

            # Add padding on all sides (50% of original dimensions)
            padding_horizontal = original_width // 2  # Left padding
            padding_vertical = original_height // 4  # Top and bottom padding

            new_width = (
                original_width + padding_horizontal + (original_width // 4)
            )  # Left + right padding
            new_height = original_height + (
                2 * padding_vertical
            )  # Top + bottom padding

            # Adaptive padding color: detect background (most common pixel value)
            if len(image.shape) == 2:
                # Grayscale image - check if binary (only 0 and 255)
                unique_values = np.unique(image)
                if len(unique_values) <= 2 and (
                    0 in unique_values or 255 in unique_values
                ):
                    # Binary image - use most common value as background
                    values, counts = np.unique(image, return_counts=True)
                    background_color = int(values[np.argmax(counts)])
                else:
                    # Grayscale with multiple values - use white
                    background_color = 255

                padded_image = Image.new(
                    "L", (new_width, new_height), color=background_color
                )
            else:
                # RGB - use white background
                padded_image = Image.new(
                    "RGB", (new_width, new_height), color=(255, 255, 255)
                )

            # Paste original image centered with padding
            padded_image.paste(pil_image, (padding_horizontal, padding_vertical))
            pil_image = padded_image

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
    CAPTCHA solver using PaddleOCR with Strategy pattern for preprocessing.

    Uses pluggable preprocessing strategies from captcha_strategies module.
    Strategies are tried in priority order until one succeeds.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.confidence_threshold = settings.CAPTCHA_CONFIDENCE_THRESHOLD
        self.ocr: PaddleOCR | None = None
        self.log = structlog.get_logger(__name__)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.storage = CaptchaStorage()
        self.current_session_id: str | None = None
        self._strategy_registry = get_default_registry()

    async def initialize(self) -> None:
        """Initialize PaddleOCR in thread pool to avoid blocking."""
        if not HAS_PADDLEOCR:
            raise CAPTCHAException("PaddleOCR is not installed")

        try:
            self.log.info("Initializing PaddleOCR for CAPTCHA solving")

            import asyncio

            loop = asyncio.get_event_loop()

            def _init_ocr():
                return PaddleOCR(
                    use_angle_cls=False,
                    lang="en",
                    det_db_box_thresh=0.3,
                    det_db_unclip_ratio=2.5,
                )

            self.ocr = await loop.run_in_executor(self.executor, _init_ocr)
            self.log.info("PaddleOCR initialized successfully")

        except Exception as e:
            self.log.error("Failed to initialize PaddleOCR", error=str(e))
            raise CAPTCHAException(f"Failed to initialize PaddleOCR: {str(e)}")

    async def solve(
        self, image_bytes: bytes, use_multi_strategy: bool = True
    ) -> tuple[str, float]:
        """
        Solve CAPTCHA using multi-strategy preprocessing.

        Tries strategies in priority order until one produces acceptable results.

        Args:
            image_bytes: Raw CAPTCHA image bytes
            use_multi_strategy: Try multiple strategies (default: True)

        Returns:
            Tuple of (cleaned_text, confidence)
        """
        try:
            # Generate session ID and save original
            self.current_session_id = self.storage.get_session_id()
            self.storage.save_original(image_bytes, self.current_session_id)

            if not self.ocr:
                raise CAPTCHAException("OCR not initialized. Call initialize() first.")

            # Decode image once
            image = decode_image(image_bytes)

            # Get strategies to try
            strategies = (
                self._strategy_registry.get_all()
                if use_multi_strategy
                else [self._strategy_registry.get("optimized")]
            )

            best_result: Optional[tuple[str, float, str]] = None
            best_confidence = 0.0

            for idx, strategy in enumerate(strategies, 1):
                if strategy is None:
                    continue

                try:
                    result = await self._try_strategy(
                        image, strategy, idx, len(strategies)
                    )

                    if result:
                        text, confidence = result

                        # Optimized strategy with text = immediate success
                        if strategy.name == "optimized" and text:
                            self.log.info(
                                "CAPTCHA solved with optimized strategy",
                                text=text,
                                confidence=f"{confidence:.2%}",
                            )
                            best_result = (text, confidence, strategy.name)
                            break

                        # High confidence = success
                        if confidence >= CaptchaConstants.CONFIDENCE_THRESHOLD:
                            best_result = (text, confidence, strategy.name)
                            break

                        # Track best so far
                        if confidence > best_confidence:
                            best_result = (text, confidence, strategy.name)
                            best_confidence = confidence

                except Exception as e:
                    self.log.warning(
                        "Strategy failed",
                        strategy=strategy.name,
                        error=str(e),
                    )
                    continue

            if not best_result:
                raise CAPTCHAException("All strategies failed")

            cleaned_text, avg_confidence, used_strategy = best_result

            # Save logs
            self._save_session_log(cleaned_text, avg_confidence, used_strategy)

            self.log.info(
                "CAPTCHA solved",
                text=cleaned_text,
                confidence=f"{avg_confidence:.2%}",
                strategy=used_strategy,
            )

            return cleaned_text, avg_confidence

        except Exception as e:
            if self.current_session_id:
                try:
                    self.storage.save_log(self.current_session_id, error=str(e))
                except Exception:
                    pass
            self.log.error("CAPTCHA solving failed", error=str(e))
            raise CAPTCHAException(f"Failed to solve CAPTCHA: {str(e)}")

    async def _try_strategy(
        self,
        image: np.ndarray,
        strategy: PreprocessingStrategy,
        attempt_num: int,
        total_attempts: int,
    ) -> Optional[tuple[str, float]]:
        """Try a single preprocessing strategy."""
        self.log.info(
            f"Attempt {attempt_num}/{total_attempts}: {strategy.name}",
            description=strategy.description,
        )

        # Preprocess image
        preprocessed = strategy.preprocess(image)

        # Convert to RGB for PaddleOCR
        if len(preprocessed.shape) == 2:
            if HAS_OPENCV:
                ocr_image = cv2.cvtColor(preprocessed, cv2.COLOR_GRAY2RGB)
            else:
                ocr_image = np.stack([preprocessed] * 3, axis=-1)
        else:
            ocr_image = preprocessed

        # Run OCR
        import asyncio

        loop = asyncio.get_event_loop()
        ocr_result = await loop.run_in_executor(
            self.executor, lambda: self.ocr.ocr(ocr_image)
        )

        # Extract text and confidence
        raw_text, confidences = self._extract_ocr_result(ocr_result)

        if not raw_text:
            return None

        cleaned_text = self._postprocess(raw_text)
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0

        self.log.info(
            f"Strategy '{strategy.name}' result",
            text=cleaned_text,
            confidence=f"{avg_confidence:.2%}",
        )

        return cleaned_text, avg_confidence

    def _extract_ocr_result(self, ocr_result) -> tuple[str, List[float]]:
        """Extract text and confidence from OCR result (handles multiple formats)."""
        raw_text = ""
        confidences: List[float] = []

        if not ocr_result or len(ocr_result) == 0:
            return raw_text, confidences

        for page_result in ocr_result:
            # PaddleOCR v5 format (dict-like with rec_texts)
            if hasattr(page_result, "get") and "rec_texts" in page_result:
                rec_texts = page_result.get("rec_texts", [])
                rec_scores = page_result.get("rec_scores", [])
                for text, score in zip(rec_texts, rec_scores):
                    raw_text += str(text) if text else ""
                    if score:
                        confidences.append(float(score))

            # Legacy dict format
            elif isinstance(page_result, dict):
                text = page_result.get("rec_text", "")
                confidence = page_result.get("rec_score", 0.0)
                raw_text += text
                if confidence:
                    confidences.append(confidence)

            # Legacy list/tuple format
            elif isinstance(page_result, (list, tuple)) and len(page_result) > 1:
                text = (
                    page_result[1][0]
                    if isinstance(page_result[1], (list, tuple))
                    else page_result[1]
                )
                confidence = (
                    page_result[1][1]
                    if isinstance(page_result[1], (list, tuple))
                    and len(page_result[1]) > 1
                    else 0.0
                )
                raw_text += str(text)
                confidences.append(confidence)

        return raw_text, confidences

    def _postprocess(self, raw_text: str) -> str:
        """Clean OCR output: lowercase, alphanumeric only, fix common mistakes."""
        text = raw_text.lower()
        text = "".join(c for c in text if c.isalnum())

        # Fix common OCR mistakes
        if len(text) > 0:
            if text[0] == "l":
                text = "1" + text[1:] if len(text) > 1 else "1"
            if len(text) > 1 and text[-1] == "l":
                text = text[:-1] + "1"

        # Validate length
        target_length = CaptchaConstants.CHARACTER_LENGTH
        if len(text) > target_length:
            text = text[:target_length]

        return text

    def _save_session_log(self, text: str, confidence: float, strategy: str) -> None:
        """Save session logs and preprocessed image."""
        try:
            self.storage.save_log(
                self.current_session_id,
                original_text=text,
                cleaned_text=text,
                confidence=confidence,
                metadata={"strategy": strategy},
            )
        except Exception as e:
            self.log.warning("Failed to save logs", error=str(e))

    # Keep legacy method for backwards compatibility
    def postprocess(self, raw_text: str) -> str:
        """Clean OCR output (legacy method, use _postprocess internally)."""
        return self._postprocess(raw_text)

    async def solve_with_validation(
        self,
        image_bytes: bytes,
        validator: Callable[[str], Awaitable[bool]] | None = None,
    ) -> str:
        """Solve with optional validation callback."""
        max_attempts = self.settings.CAPTCHA_MAX_ATTEMPTS
        attempt = 0

        while attempt < max_attempts:
            try:
                text, confidence = await self.solve(image_bytes)

                if confidence < self.confidence_threshold:
                    self.log.warning(
                        "Low confidence solution",
                        text=text,
                        confidence=confidence,
                    )

                if validator:
                    is_valid = await validator(text)
                    if is_valid:
                        return text
                    attempt += 1
                    continue
                else:
                    return text

            except CAPTCHAException:
                raise
            except Exception as e:
                attempt += 1
                if attempt >= max_attempts:
                    raise CAPTCHAException(f"Failed after {attempt} attempts: {str(e)}")

        raise CAPTCHAException(f"Failed after {max_attempts} attempts")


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
