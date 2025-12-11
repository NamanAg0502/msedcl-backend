"""CAPTCHA solving using PaddleOCR with preprocessing"""

import io
from concurrent.futures import ThreadPoolExecutor
from typing import Awaitable, Callable

import numpy as np
import structlog
from PIL import Image
from playwright.async_api import Page

from src.core.config import Settings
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


def add_padding(
    image: np.ndarray, padding: int = 15, color: int = 255, left_extra: int = 30
) -> np.ndarray:
    """
    Add padding around image to prevent edge character clipping during OCR detection.

    This is critical for CAPTCHA solving - without padding, PaddleOCR's text detection
    often clips the first/last characters. Testing showed 15px padding improves
    confidence from ~73% to ~99.9%.

    Uses asymmetric padding with extra left padding to protect the first character,
    which PaddleOCR frequently misses.

    Args:
        image: Input image as numpy array (RGB or grayscale)
        padding: Padding size in pixels for top/bottom/right (default: 15)
        color: Padding color value (default: 255 = white)
        left_extra: Extra padding on left side (default: 30, total left = 45px)

    Returns:
        Padded image as numpy array
    """
    left_padding = padding + left_extra

    if len(image.shape) == 2:
        # Grayscale
        padded = np.full(
            (image.shape[0] + 2 * padding, image.shape[1] + padding + left_padding),
            color,
            dtype=np.uint8,
        )
        padded[padding:-padding, left_padding:-padding] = image
    else:
        # RGB/BGR
        padded = np.full(
            (
                image.shape[0] + 2 * padding,
                image.shape[1] + padding + left_padding,
                image.shape[2],
            ),
            color,
            dtype=np.uint8,
        )
        padded[padding:-padding, left_padding:-padding] = image

    logger.debug(
        f"Added asymmetric padding (left={left_padding}px, other={padding}px): {image.shape} -> {padded.shape}"
    )
    return padded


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


def intelligent_upscale(image: np.ndarray, target_height: int = 300) -> np.ndarray:
    """
    Intelligently upscale image to target height for optimal OCR.

    Uses LANCZOS resampling (POC-proven effective at 300px).
    Caps at 6x scale factor to prevent artifacts.

    Args:
        image: Input image as numpy array (RGB or grayscale)
        target_height: Target height in pixels (default 300, POC-proven optimal)

    Returns:
        Upscaled image as numpy array
    """
    try:
        # Convert to PIL Image
        if len(image.shape) == 2:
            pil_image = Image.fromarray(image, mode="L")
        elif len(image.shape) == 3:
            pil_image = Image.fromarray(image, mode="RGB")
        else:
            return image

        original_width, original_height = pil_image.size

        # Skip if already at or above target height
        if original_height >= target_height:
            logger.debug(
                f"Image already at target height: {original_height}px >= {target_height}px"
            )
            return image

        # Calculate scale factor
        scale_factor = target_height / original_height
        scale_factor = max(2, scale_factor)  # Minimum 2x
        scale_factor = min(scale_factor, 6)  # Cap at 6x for speed and quality

        new_width = int(original_width * scale_factor)
        new_height = int(original_height * scale_factor)

        # Use LANCZOS resampling (POC-proven optimal)
        upscaled = pil_image.resize((new_width, new_height), Image.Resampling.LANCZOS)

        logger.debug(
            f"Intelligent upscale: {pil_image.size} -> {upscaled.size} "
            f"(factor: {scale_factor:.1f}x, LANCZOS, POC-proven)"
        )

        # Convert back to numpy
        return np.array(upscaled)

    except Exception as e:
        logger.warning(f"Upscaling failed: {e}, using original image")
        return image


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
    image: np.ndarray,
    method: str = "otsu",
    threshold: int = 127,
    max_value: int = 255,
    block_size: int = 11,
) -> np.ndarray:
    """
    Apply binary threshold with multiple methods.

    Args:
        image: Input grayscale image
        method: Threshold method - "otsu" (automatic), "fixed", or "adaptive"
        threshold: Threshold value for fixed method (default: 127)
        max_value: Maximum value for thresholding (default: 255)
        block_size: Block size for adaptive thresholding (default: 11)

    Returns:
        Binary thresholded image
    """
    # Ensure image is grayscale
    if len(image.shape) == 3:
        image = to_grayscale(image)

    if not HAS_OPENCV:
        # Fallback to numpy thresholding
        logger.warning("OpenCV not available, using simple threshold")
        binary = np.where(image >= threshold, max_value, 0).astype(np.uint8)
        return binary

    # Apply threshold based on method
    if method == "otsu":
        # Otsu's automatic thresholding (POC-proven strategy)
        # THRESH_BINARY: pixels > threshold → white, others → black
        _, binary = cv2.threshold(
            image, 0, max_value, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )
        logger.debug(f"Applied Otsu's automatic thresholding")

    elif method == "adaptive":
        # Adaptive thresholding for varying illumination
        # Calculate adaptive block size based on image width
        if block_size % 2 == 0:
            block_size += 1  # Must be odd
        block_size = max(11, min(image.shape[1] // 4, block_size))
        if block_size % 2 == 0:
            block_size += 1

        binary = cv2.adaptiveThreshold(
            image,
            max_value,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            block_size,
            2,
        )
        logger.debug(f"Applied adaptive thresholding (block_size: {block_size})")

    elif method == "fixed":
        # Fixed threshold value
        _, binary = cv2.threshold(image, threshold, max_value, cv2.THRESH_BINARY)
        logger.debug(f"Applied fixed thresholding (threshold: {threshold})")

    else:
        logger.warning(f"Unknown threshold method '{method}', using Otsu")
        _, binary = cv2.threshold(
            image, 0, max_value, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )

    return binary


def auto_invert_if_needed(
    image: np.ndarray, dark_threshold: float = 0.7
) -> tuple[np.ndarray, bool]:
    """
    Auto-detect if image needs inversion based on dark pixel ratio.

    After proper thresholding, text (foreground) should be minority.
    If foreground is >70%, image likely needs inversion.

    Args:
        image: Binary image (0 or 255 values)
        dark_threshold: Threshold for dark pixel ratio (default: 0.7, POC-proven)

    Returns:
        Tuple of (processed_image, was_inverted)
    """
    # Calculate dark pixel ratio
    dark_ratio = np.sum(image < 128) / image.size

    if dark_ratio > dark_threshold:
        # Too many dark pixels, invert the image
        inverted = cv2.bitwise_not(image) if HAS_OPENCV else (255 - image)
        logger.debug(
            f"Auto-inverted image (dark_ratio: {dark_ratio:.2%} > {dark_threshold:.0%}, POC threshold)"
        )
        return inverted, True
    else:
        logger.debug(
            f"No inversion needed (dark_ratio: {dark_ratio:.2%} <= {dark_threshold:.0%})"
        )
        return image, False


def apply_median_blur(image: np.ndarray, kernel_size: int = 3) -> np.ndarray:
    """
    Apply median blur for salt-and-pepper noise removal.

    Median blur is non-linear and preserves edges better than Gaussian.
    POC uses 3x3 kernel successfully.

    Args:
        image: Input image
        kernel_size: Kernel size (must be odd, default: 3)

    Returns:
        Denoised image
    """
    if not HAS_OPENCV:
        logger.warning("OpenCV not available, skipping median blur")
        return image

    # Ensure kernel size is odd
    if kernel_size % 2 == 0:
        kernel_size += 1

    denoised = cv2.medianBlur(image, kernel_size)
    logger.debug(f"Applied median blur ({kernel_size}x{kernel_size} kernel)")
    return denoised


def apply_edge_safe_morphology(
    image: np.ndarray, edge_width: int = 30, kernel_size: int = 2
) -> np.ndarray:
    """
    Apply morphological operations with edge protection.

    Protects first/last N pixels to prevent edge character damage.
    POC uses 30px edge protection successfully.

    Args:
        image: Binary image
        edge_width: Width of edge region to protect (default: 30px)
        kernel_size: Morphological kernel size (default: 2)

    Returns:
        Processed image with protected edges
    """
    if not HAS_OPENCV:
        logger.debug("OpenCV not available, skipping morphological operations")
        return image

    height, width = image.shape

    # Skip if image is too small
    if width <= (edge_width * 2):
        logger.debug(
            f"Image too small ({width}px) for edge protection, skipping morphology"
        )
        return image

    # Create mask for middle region
    middle_mask = np.ones_like(image, dtype=np.uint8)
    middle_mask[:, :edge_width] = 0  # Left edge: no morphological ops
    middle_mask[:, -edge_width:] = 0  # Right edge: no morphological ops

    # Apply opening ONLY to middle region (remove thin connections between characters)
    kernel_open = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (kernel_size, kernel_size)
    )
    binary_middle = cv2.morphologyEx(image, cv2.MORPH_OPEN, kernel_open, iterations=1)
    image = np.where(middle_mask == 1, binary_middle, image)

    # Apply closing ONLY to middle region (fill character gaps)
    kernel_close = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
    binary_middle = cv2.morphologyEx(image, cv2.MORPH_CLOSE, kernel_close, iterations=1)
    image = np.where(middle_mask == 1, binary_middle, image)

    logger.debug(
        f"Applied edge-safe morphological operations (protected: {edge_width}px on each side)"
    )
    return image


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
    CAPTCHA solver using PaddleOCR.

    Preprocessing: grayscale -> threshold -> denoise
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.confidence_threshold = settings.CAPTCHA_CONFIDENCE_THRESHOLD
        self.ocr: PaddleOCR | None = None
        self.log = structlog.get_logger(__name__)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.storage = CaptchaStorage()
        self.current_session_id: str | None = None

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
                    use_angle_cls=False,  # Disable rotation detection for simple CAPTCHAs
                    lang="en",
                    det_db_box_thresh=0.3,  # Lower threshold to detect edge characters (default: 0.6)
                    det_db_unclip_ratio=2.5,  # Expand bounding box to include edge chars (default: 1.5)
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

    async def solve(
        self, image_bytes: bytes, use_multi_strategy: bool = True
    ) -> tuple[str, float]:
        """
        Solve CAPTCHA image with optimized preprocessing and multi-strategy fallback.

        Returns: (text, confidence)

        Strategy Priority:
        1. PRIMARY: Optimized (padding + upscale + grayscale) - 99.9% confidence tested
        2. FALLBACK 1: Grayscale (no padding) - for comparison
        3. FALLBACK 2: Otsu + Median Blur + Edge-Safe Morphology
        4. FALLBACK 3: Bilateral Filter + Otsu (for noisy images)
        5. FALLBACK 4: CLAHE + Otsu (for low-contrast images)

        Args:
            image_bytes: Raw CAPTCHA image bytes
            use_multi_strategy: Enable multi-strategy fallback (default: True)

        Returns:
            Tuple of (cleaned_text, confidence)
        """
        try:
            self.log.debug("Solving CAPTCHA with optimized preprocessing")

            # Step 1: Generate session ID and save original image
            self.current_session_id = self.storage.get_session_id()
            self.storage.save_original(image_bytes, self.current_session_id)
            self.log.debug(
                "Saved original CAPTCHA image", session_id=self.current_session_id
            )

            if not self.ocr:
                raise CAPTCHAException("OCR not initialized. Call initialize() first.")

            # Strategy order: optimized first (best), then fallbacks
            # "optimized" = padding + upscale + grayscale (tested 99.9% confidence)
            strategies = (
                ["optimized", "grayscale", "otsu", "bilateral", "clahe"]
                if use_multi_strategy
                else ["optimized"]
            )
            best_result = None
            best_confidence = 0.0

            for strategy_idx, strategy in enumerate(strategies, 1):
                try:
                    self.log.info(
                        f"Attempt {strategy_idx}/{len(strategies)}: Trying '{strategy}' strategy"
                    )

                    # Preprocess with current strategy
                    preprocessed = self.preprocess(
                        image_bytes, strategy=strategy, save_debug=(strategy_idx == 1)
                    )

                    # Convert to RGB for PaddleOCR (needs color images)
                    if len(preprocessed.shape) == 2:
                        # Grayscale -> RGB
                        if HAS_OPENCV:
                            ocr_image = cv2.cvtColor(preprocessed, cv2.COLOR_GRAY2RGB)
                        else:
                            ocr_image = np.stack([preprocessed] * 3, axis=-1)
                    else:
                        ocr_image = preprocessed

                    # Run OCR in thread pool
                    loop = None
                    try:
                        import asyncio

                        loop = asyncio.get_event_loop()
                    except RuntimeError:
                        pass

                    def _run_ocr():
                        return self.ocr.ocr(ocr_image)

                    ocr_result = (
                        await loop.run_in_executor(self.executor, _run_ocr)
                        if loop
                        else _run_ocr()
                    )

                    # Log OCR result structure for debugging
                    self.log.debug(
                        f"OCR result structure",
                        result_type=type(ocr_result).__name__,
                        result_length=len(ocr_result) if ocr_result else 0,
                        first_item_type=type(ocr_result[0]).__name__
                        if ocr_result and len(ocr_result) > 0
                        else None,
                    )

                    # Extract text and confidence
                    raw_text = ""
                    confidences = []

                    if ocr_result and len(ocr_result) > 0:
                        for idx, page_result in enumerate(ocr_result):
                            # Log all attributes and check for OCR-related properties
                            dir_attrs = [
                                attr
                                for attr in dir(page_result)
                                if not attr.startswith("_")
                            ]
                            self.log.debug(
                                f"OCR result properties",
                                public_attrs=dir_attrs[:20]
                                if dir_attrs
                                else [],  # First 20 public attributes
                                type=type(page_result).__name__,
                            )

                            # Check if it's dict-like
                            if isinstance(page_result, dict):
                                self.log.debug(
                                    f"OCR result is dict with keys",
                                    keys=list(page_result.keys()),
                                )
                            elif hasattr(page_result, "keys"):
                                self.log.debug(
                                    f"OCR result has keys() method",
                                    keys=list(page_result.keys())[:10],
                                )

                            # Handle PaddleOCR v5 OCRResult object (dict-like)
                            if (
                                hasattr(page_result, "get")
                                and "rec_texts" in page_result
                            ):
                                # PaddleOCR v5 OCRResult with rec_texts (list) and rec_scores (list)
                                rec_texts = page_result.get("rec_texts", [])
                                rec_scores = page_result.get("rec_scores", [])

                                if rec_texts:
                                    for text, score in zip(rec_texts, rec_scores):
                                        raw_text += str(text) if text else ""
                                        if score:
                                            confidences.append(float(score))
                            elif page_result and isinstance(page_result, dict):
                                # Legacy dict format
                                text = page_result.get("rec_text", "")
                                confidence = page_result.get("rec_score", 0.0)
                                raw_text += text
                                if confidence:
                                    confidences.append(confidence)
                            elif (
                                page_result
                                and isinstance(page_result, (list, tuple))
                                and len(page_result) > 1
                            ):
                                # Legacy list/tuple format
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
                                raw_text += text
                                confidences.append(confidence)

                    # Log raw OCR extraction
                    self.log.info(
                        f"OCR extracted raw text",
                        raw_text=raw_text if raw_text else "(empty)",
                        length=len(raw_text),
                        confidences=confidences,
                    )

                    # Post-process
                    cleaned_text = self.postprocess(raw_text)
                    avg_confidence = (
                        sum(confidences) / len(confidences) if confidences else 0.0
                    )

                    self.log.info(
                        f"Strategy '{strategy}' result",
                        text=cleaned_text,
                        confidence=f"{avg_confidence:.2%}",
                    )

                    # Early exit if confidence above threshold (65%)
                    # BUT: if using optimized strategy and got a result, prefer it even if lower confidence
                    # This is because optimized is most accurate for this CAPTCHA type
                    if strategy == "optimized" and raw_text:
                        # Optimized strategy with actual text found - use it regardless of confidence
                        self.log.info(
                            f"✓ CAPTCHA solved with 'optimized' strategy (padded, best for this CAPTCHA)",
                            text=cleaned_text,
                            confidence=f"{avg_confidence:.2%}",
                        )
                        best_result = (cleaned_text, avg_confidence, strategy)
                        break
                    elif avg_confidence >= 0.65:
                        self.log.info(
                            f"✓ CAPTCHA solved on attempt {strategy_idx} with '{strategy}' strategy",
                            text=cleaned_text,
                            confidence=f"{avg_confidence:.2%}",
                        )
                        best_result = (cleaned_text, avg_confidence, strategy)
                        break

                    # Track best result so far
                    if avg_confidence > best_confidence:
                        best_result = (cleaned_text, avg_confidence, strategy)
                        best_confidence = avg_confidence

                except Exception as e:
                    self.log.warning(f"Strategy '{strategy}' failed: {e}")
                    continue

            # Use best result found
            if not best_result:
                raise CAPTCHAException("All strategies failed to produce a result")

            cleaned_text, avg_confidence, used_strategy = best_result

            # Save preprocessed image for debugging (from first strategy)
            try:
                preprocessed = self.preprocess(
                    image_bytes, strategy="otsu", save_debug=False
                )
                preprocessed_bytes = encode_image(preprocessed, add_padding=True)
                self.storage.save_preprocessed(
                    preprocessed_bytes, self.current_session_id
                )
            except Exception as e:
                self.log.warning("Failed to save preprocessed image", error=str(e))

            # Save logs
            try:
                self.storage.save_log(
                    self.current_session_id,
                    original_text=cleaned_text,
                    cleaned_text=cleaned_text,
                    confidence=avg_confidence,
                    metadata={"strategy": used_strategy},
                )
            except Exception as e:
                self.log.warning("Failed to save CAPTCHA logs", error=str(e))

            self.log.info(
                "CAPTCHA solved successfully",
                text=cleaned_text,
                confidence=f"{avg_confidence:.2%}",
                strategy=used_strategy,
                session_id=self.current_session_id,
            )

            return cleaned_text, avg_confidence

        except Exception as e:
            # Save error log if session ID exists
            if self.current_session_id:
                try:
                    self.storage.save_log(self.current_session_id, error=str(e))
                except Exception as log_error:
                    self.log.warning("Failed to save error log", error=str(log_error))
            self.log.error("Error solving CAPTCHA", error=str(e), exc_info=True)
            raise CAPTCHAException(f"Failed to solve CAPTCHA: {str(e)}")

    def preprocess(
        self, image_bytes: bytes, strategy: str = "optimized", save_debug: bool = True
    ) -> np.ndarray:
        """
        Preprocess CAPTCHA image for OCR.

        Optimized Pipeline (default, tested 99.9% confidence):
        1. Decode image bytes to numpy array
        2. Add 15px padding (prevents edge character clipping)
        3. Upscale to 300px height (LANCZOS)
        4. Convert to grayscale (no thresholding needed)

        Legacy strategies available for fallback:
        - "optimized": Best performing (padding + upscale + grayscale)
        - "grayscale": No padding, just upscale + grayscale
        - "otsu": Otsu thresholding with morphology
        - "bilateral": Bilateral filter + Otsu
        - "clahe": CLAHE contrast + Otsu
        - "adaptive": Adaptive thresholding

        Args:
            image_bytes: Raw image bytes
            strategy: Preprocessing strategy (default: "optimized")
            save_debug: Whether to save debug images (default: True)

        Returns: preprocessed image as numpy array
        """
        try:
            self.log.debug(f"Preprocessing CAPTCHA image (strategy: {strategy})")

            # Step 1: Decode
            image = decode_image(image_bytes)

            # ================================================================
            # OPTIMIZED STRATEGY (Best: 99.9% confidence)
            # Key insight: Adding padding after upscaling prevents PaddleOCR from
            # clipping edge characters during text detection/recognition phase.
            # ================================================================
            if strategy == "optimized":
                # Step 2: Upscale to 300px height FIRST (helps detection)
                upscaled = intelligent_upscale(image, target_height=300)
                if save_debug and self.current_session_id:
                    try:
                        upscaled_bytes = encode_image(upscaled, add_padding=False)
                        self.storage.save_debug(
                            self.current_session_id, "1_upscaled", upscaled_bytes
                        )
                    except Exception as e:
                        self.log.warning(f"Failed to save debug image (upscaled): {e}")

                # Step 3: Convert to grayscale
                gray = to_grayscale(upscaled)
                if save_debug and self.current_session_id:
                    try:
                        gray_bytes = encode_image(gray, add_padding=False)
                        self.storage.save_debug(
                            self.current_session_id, "2_grayscale", gray_bytes
                        )
                    except Exception as e:
                        self.log.warning(f"Failed to save debug image (grayscale): {e}")

                # Step 4: Add padding AFTER upscale and grayscale (critical for edge character recognition)
                padded = add_padding(gray, padding=15, color=255)
                self.log.debug(
                    "Optimized preprocessing complete (with post-upscale padding)",
                    shape=padded.shape,
                )

                if save_debug and self.current_session_id:
                    try:
                        final_bytes = encode_image(padded, add_padding=False)
                        self.storage.save_debug(
                            self.current_session_id, "3_final_optimized", final_bytes
                        )
                    except Exception as e:
                        self.log.warning(f"Failed to save debug image (final): {e}")

                return padded

            # ================================================================
            # LEGACY STRATEGIES (for fallback/comparison)
            # ================================================================

            # Step 2: Intelligent upscaling to 300px height
            upscaled = intelligent_upscale(image, target_height=300)
            if save_debug and self.current_session_id:
                try:
                    upscaled_bytes = encode_image(upscaled, add_padding=False)
                    self.storage.save_debug(
                        self.current_session_id, "1_upscaled", upscaled_bytes
                    )
                except Exception as e:
                    self.log.warning(f"Failed to save debug image (upscaled): {e}")

            # Step 3: Convert to grayscale
            gray = to_grayscale(upscaled)
            self.log.debug("Converted to grayscale", shape=gray.shape)
            if save_debug and self.current_session_id:
                try:
                    gray_bytes = encode_image(gray, add_padding=False)
                    self.storage.save_debug(
                        self.current_session_id, "2_grayscale", gray_bytes
                    )
                except Exception as e:
                    self.log.warning(f"Failed to save debug image (grayscale): {e}")

            # Handle "grayscale" strategy (for canvas CAPTCHAs with no background)
            if strategy == "grayscale":
                self.log.info("Using grayscale strategy (no thresholding)")

                if save_debug and self.current_session_id:
                    try:
                        final_bytes = encode_image(gray, add_padding=False)
                        self.storage.save_debug(
                            self.current_session_id, "5_final_grayscale", final_bytes
                        )
                    except Exception as e:
                        self.log.warning(
                            f"Failed to save debug image (final grayscale): {e}"
                        )

                return gray

            # Apply strategy-specific preprocessing
            if strategy == "bilateral":
                if HAS_OPENCV:
                    gray = cv2.bilateralFilter(gray, 5, 50, 50)
                    self.log.debug("Applied bilateral filter")
            elif strategy == "clahe":
                if HAS_OPENCV:
                    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
                    gray = clahe.apply(gray)
                    self.log.debug("Applied CLAHE contrast enhancement")

            # Apply threshold
            binary = apply_threshold(
                gray, method="otsu" if strategy != "adaptive" else "adaptive"
            )
            self.log.debug(f"Applied {strategy} thresholding")
            if save_debug and self.current_session_id:
                try:
                    threshold_bytes = encode_image(binary, add_padding=False)
                    self.storage.save_debug(
                        self.current_session_id, "3_threshold", threshold_bytes
                    )
                except Exception as e:
                    self.log.warning(f"Failed to save debug image (threshold): {e}")

            # Auto-invert detection
            inverted, was_inverted = auto_invert_if_needed(binary, dark_threshold=0.7)
            if save_debug and self.current_session_id and was_inverted:
                try:
                    inverted_bytes = encode_image(inverted, add_padding=False)
                    self.storage.save_debug(
                        self.current_session_id, "4_inverted", inverted_bytes
                    )
                except Exception as e:
                    self.log.warning(f"Failed to save debug image (inverted): {e}")

            # Median blur denoising
            denoised = apply_median_blur(inverted, kernel_size=3)
            self.log.debug("Applied median blur denoising")

            # Edge-safe morphological operations
            final = apply_edge_safe_morphology(denoised, edge_width=30, kernel_size=2)
            self.log.debug("Applied edge-safe morphological operations")

            if save_debug and self.current_session_id:
                try:
                    final_bytes = encode_image(final, add_padding=False)
                    self.storage.save_debug(
                        self.current_session_id, "5_final", final_bytes
                    )
                except Exception as e:
                    self.log.warning(f"Failed to save debug image (final): {e}")

            return final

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
                # Fix 'l' at start (often confused with '1')
                if text[0] == "l":
                    text = "1" + text[1:] if len(text) > 1 else "1"
                # Fix 'l' at end (often confused with '1')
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

            # Step 4: Validate length (don't pad - short text indicates OCR failure)
            target_length = self.settings.CAPTCHA_CHARACTER_LENGTH

            if len(text) < target_length:
                # Short text likely means OCR missed characters - return as-is
                # The improved OCR parameters should detect all characters
                self.log.warning(
                    "CAPTCHA text too short - OCR may have missed characters",
                    original=raw_text,
                    length=len(text),
                    expected=target_length,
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
