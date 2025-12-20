"""CAPTCHA preprocessing strategies using Strategy pattern.

This module implements the Strategy pattern for CAPTCHA image preprocessing,
making it easy to add, remove, or modify preprocessing approaches.

Each strategy encapsulates a specific preprocessing pipeline.
"""

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Type

import numpy as np
import structlog

from src.core.constants import CaptchaConstants

logger = structlog.get_logger(__name__)

# Try to import opencv for advanced denoising
try:
    import cv2

    HAS_OPENCV = True
except ImportError:
    HAS_OPENCV = False
    logger.warning("OpenCV not available, some strategies will be limited")


# =============================================================================
# Image Processing Utilities (shared across strategies)
# =============================================================================


def to_grayscale(image: np.ndarray) -> np.ndarray:
    """Convert RGB/BGR to grayscale."""
    if len(image.shape) == 2:
        return image
    elif len(image.shape) == 3 and image.shape[2] == 3:
        gray = 0.299 * image[:, :, 0] + 0.587 * image[:, :, 1] + 0.114 * image[:, :, 2]
        return gray.astype(np.uint8)
    return image


def add_padding(
    image: np.ndarray,
    padding: int = CaptchaConstants.PADDING_SIZE,
    color: int = 255,
    left_extra: int = CaptchaConstants.LEFT_EXTRA_PADDING,
) -> np.ndarray:
    """Add asymmetric padding around image to prevent edge character clipping."""
    left_padding = padding + left_extra

    if len(image.shape) == 2:
        padded = np.full(
            (image.shape[0] + 2 * padding, image.shape[1] + padding + left_padding),
            color,
            dtype=np.uint8,
        )
        padded[padding:-padding, left_padding:-padding] = image
    else:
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

    return padded


def intelligent_upscale(
    image: np.ndarray, target_height: int = CaptchaConstants.TARGET_HEIGHT
) -> np.ndarray:
    """Upscale image to target height using LANCZOS resampling."""
    from PIL import Image

    if len(image.shape) == 2:
        pil_image = Image.fromarray(image, mode="L")
    elif len(image.shape) == 3:
        pil_image = Image.fromarray(image, mode="RGB")
    else:
        return image

    original_width, original_height = pil_image.size

    if original_height >= target_height:
        return image

    scale_factor = target_height / original_height
    scale_factor = max(CaptchaConstants.MIN_SCALE_FACTOR, scale_factor)
    scale_factor = min(scale_factor, CaptchaConstants.MAX_SCALE_FACTOR)

    new_width = int(original_width * scale_factor)
    new_height = int(original_height * scale_factor)

    upscaled = pil_image.resize((new_width, new_height), Image.Resampling.LANCZOS)
    return np.array(upscaled)


def apply_threshold(
    image: np.ndarray,
    method: str = "otsu",
    threshold: int = 127,
    max_value: int = 255,
    block_size: int = 11,
) -> np.ndarray:
    """Apply binary threshold with multiple methods."""
    if len(image.shape) == 3:
        image = to_grayscale(image)

    if not HAS_OPENCV:
        return np.where(image >= threshold, max_value, 0).astype(np.uint8)

    if method == "otsu":
        _, binary = cv2.threshold(
            image, 0, max_value, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )
    elif method == "adaptive":
        if block_size % 2 == 0:
            block_size += 1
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
    else:  # fixed
        _, binary = cv2.threshold(image, threshold, max_value, cv2.THRESH_BINARY)

    return binary


def auto_invert_if_needed(
    image: np.ndarray, dark_threshold: float = CaptchaConstants.DARK_THRESHOLD
) -> tuple[np.ndarray, bool]:
    """Auto-detect if image needs inversion based on dark pixel ratio."""
    dark_ratio = np.sum(image < 128) / image.size

    if dark_ratio > dark_threshold:
        inverted = cv2.bitwise_not(image) if HAS_OPENCV else (255 - image)
        return inverted, True
    return image, False


def apply_median_blur(
    image: np.ndarray, kernel_size: int = CaptchaConstants.MEDIAN_KERNEL_SIZE
) -> np.ndarray:
    """Apply median blur for salt-and-pepper noise removal."""
    if not HAS_OPENCV:
        return image
    if kernel_size % 2 == 0:
        kernel_size += 1
    return cv2.medianBlur(image, kernel_size)


def apply_edge_safe_morphology(
    image: np.ndarray,
    edge_width: int = CaptchaConstants.EDGE_PROTECTION_WIDTH,
    kernel_size: int = CaptchaConstants.MORPHOLOGY_KERNEL_SIZE,
) -> np.ndarray:
    """Apply morphological operations with edge protection."""
    if not HAS_OPENCV:
        return image

    height, width = image.shape
    if width <= (edge_width * 2):
        return image

    middle_mask = np.ones_like(image, dtype=np.uint8)
    middle_mask[:, :edge_width] = 0
    middle_mask[:, -edge_width:] = 0

    kernel_open = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE, (kernel_size, kernel_size)
    )
    binary_middle = cv2.morphologyEx(image, cv2.MORPH_OPEN, kernel_open, iterations=1)
    image = np.where(middle_mask == 1, binary_middle, image)

    kernel_close = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
    binary_middle = cv2.morphologyEx(image, cv2.MORPH_CLOSE, kernel_close, iterations=1)
    image = np.where(middle_mask == 1, binary_middle, image)

    return image


# =============================================================================
# Strategy Base Class
# =============================================================================


class PreprocessingStrategy(ABC):
    """Abstract base class for CAPTCHA preprocessing strategies."""

    def __init__(self):
        self.log = structlog.get_logger(self.__class__.__name__)

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique name identifying this strategy."""
        pass

    @property
    def priority(self) -> int:
        """Priority for strategy ordering (lower = higher priority)."""
        return 100

    @property
    def description(self) -> str:
        """Human-readable description of the strategy."""
        return "Base preprocessing strategy"

    @abstractmethod
    def preprocess(self, image: np.ndarray) -> np.ndarray:
        """
        Preprocess the image for OCR.

        Args:
            image: Input image as numpy array (RGB format)

        Returns:
            Preprocessed image as numpy array
        """
        pass

    def is_available(self) -> bool:
        """Check if this strategy can be used (dependencies available)."""
        return True


# =============================================================================
# Concrete Strategies
# =============================================================================


class OptimizedStrategy(PreprocessingStrategy):
    """
    Optimized strategy - best performing (99.9% confidence in testing).

    Pipeline: upscale -> grayscale -> padding
    Key insight: Adding padding AFTER upscaling prevents edge character clipping.
    """

    @property
    def name(self) -> str:
        return "optimized"

    @property
    def priority(self) -> int:
        return 1  # Highest priority

    @property
    def description(self) -> str:
        return "Optimized: upscale -> grayscale -> padding (best performance)"

    def preprocess(self, image: np.ndarray) -> np.ndarray:
        # Step 1: Upscale to target height
        upscaled = intelligent_upscale(
            image, target_height=CaptchaConstants.TARGET_HEIGHT
        )

        # Step 2: Convert to grayscale
        gray = to_grayscale(upscaled)

        # Step 3: Add padding AFTER upscale (critical for edge character recognition)
        padded = add_padding(gray, padding=CaptchaConstants.PADDING_SIZE, color=255)

        self.log.debug(
            "Optimized preprocessing complete",
            original_shape=image.shape,
            final_shape=padded.shape,
        )
        return padded


class GrayscaleStrategy(PreprocessingStrategy):
    """
    Simple grayscale strategy - no thresholding.

    Pipeline: upscale -> grayscale
    Good for canvas CAPTCHAs with clean backgrounds.
    """

    @property
    def name(self) -> str:
        return "grayscale"

    @property
    def priority(self) -> int:
        return 2

    @property
    def description(self) -> str:
        return "Grayscale: upscale -> grayscale (no thresholding)"

    def preprocess(self, image: np.ndarray) -> np.ndarray:
        upscaled = intelligent_upscale(
            image, target_height=CaptchaConstants.TARGET_HEIGHT
        )
        gray = to_grayscale(upscaled)

        self.log.debug(
            "Grayscale preprocessing complete",
            original_shape=image.shape,
            final_shape=gray.shape,
        )
        return gray


class OtsuStrategy(PreprocessingStrategy):
    """
    Otsu thresholding strategy with morphological operations.

    Pipeline: upscale -> grayscale -> Otsu threshold -> invert if needed ->
              median blur -> edge-safe morphology
    """

    @property
    def name(self) -> str:
        return "otsu"

    @property
    def priority(self) -> int:
        return 3

    @property
    def description(self) -> str:
        return "Otsu: threshold -> denoise -> morphology"

    def is_available(self) -> bool:
        return HAS_OPENCV

    def preprocess(self, image: np.ndarray) -> np.ndarray:
        upscaled = intelligent_upscale(
            image, target_height=CaptchaConstants.TARGET_HEIGHT
        )
        gray = to_grayscale(upscaled)

        # Apply Otsu thresholding
        binary = apply_threshold(gray, method="otsu")

        # Auto-invert if needed
        inverted, _ = auto_invert_if_needed(binary)

        # Median blur denoising
        denoised = apply_median_blur(
            inverted, kernel_size=CaptchaConstants.MEDIAN_KERNEL_SIZE
        )

        # Edge-safe morphological operations
        final = apply_edge_safe_morphology(denoised)

        self.log.debug(
            "Otsu preprocessing complete",
            original_shape=image.shape,
            final_shape=final.shape,
        )
        return final


class BilateralStrategy(PreprocessingStrategy):
    """
    Bilateral filter strategy for noisy images.

    Pipeline: upscale -> grayscale -> bilateral filter -> Otsu threshold ->
              invert if needed -> median blur -> morphology
    """

    @property
    def name(self) -> str:
        return "bilateral"

    @property
    def priority(self) -> int:
        return 4

    @property
    def description(self) -> str:
        return "Bilateral: filter -> Otsu (for noisy images)"

    def is_available(self) -> bool:
        return HAS_OPENCV

    def preprocess(self, image: np.ndarray) -> np.ndarray:
        upscaled = intelligent_upscale(
            image, target_height=CaptchaConstants.TARGET_HEIGHT
        )
        gray = to_grayscale(upscaled)

        # Apply bilateral filter
        filtered = cv2.bilateralFilter(gray, 5, 50, 50)

        # Apply Otsu thresholding
        binary = apply_threshold(filtered, method="otsu")

        # Auto-invert if needed
        inverted, _ = auto_invert_if_needed(binary)

        # Median blur denoising
        denoised = apply_median_blur(inverted)

        # Edge-safe morphological operations
        final = apply_edge_safe_morphology(denoised)

        self.log.debug(
            "Bilateral preprocessing complete",
            original_shape=image.shape,
            final_shape=final.shape,
        )
        return final


class CLAHEStrategy(PreprocessingStrategy):
    """
    CLAHE (Contrast Limited Adaptive Histogram Equalization) strategy.

    Pipeline: upscale -> grayscale -> CLAHE -> Otsu threshold ->
              invert if needed -> median blur -> morphology

    Good for low-contrast images.
    """

    @property
    def name(self) -> str:
        return "clahe"

    @property
    def priority(self) -> int:
        return 5

    @property
    def description(self) -> str:
        return "CLAHE: contrast enhancement -> Otsu (for low contrast)"

    def is_available(self) -> bool:
        return HAS_OPENCV

    def preprocess(self, image: np.ndarray) -> np.ndarray:
        upscaled = intelligent_upscale(
            image, target_height=CaptchaConstants.TARGET_HEIGHT
        )
        gray = to_grayscale(upscaled)

        # Apply CLAHE
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)

        # Apply Otsu thresholding
        binary = apply_threshold(enhanced, method="otsu")

        # Auto-invert if needed
        inverted, _ = auto_invert_if_needed(binary)

        # Median blur denoising
        denoised = apply_median_blur(inverted)

        # Edge-safe morphological operations
        final = apply_edge_safe_morphology(denoised)

        self.log.debug(
            "CLAHE preprocessing complete",
            original_shape=image.shape,
            final_shape=final.shape,
        )
        return final


class AdaptiveThresholdStrategy(PreprocessingStrategy):
    """
    Adaptive thresholding strategy for varying illumination.

    Pipeline: upscale -> grayscale -> adaptive threshold ->
              invert if needed -> median blur -> morphology
    """

    @property
    def name(self) -> str:
        return "adaptive"

    @property
    def priority(self) -> int:
        return 6

    @property
    def description(self) -> str:
        return "Adaptive: adaptive threshold (for varying illumination)"

    def is_available(self) -> bool:
        return HAS_OPENCV

    def preprocess(self, image: np.ndarray) -> np.ndarray:
        upscaled = intelligent_upscale(
            image, target_height=CaptchaConstants.TARGET_HEIGHT
        )
        gray = to_grayscale(upscaled)

        # Apply adaptive thresholding
        binary = apply_threshold(gray, method="adaptive")

        # Auto-invert if needed
        inverted, _ = auto_invert_if_needed(binary)

        # Median blur denoising
        denoised = apply_median_blur(inverted)

        # Edge-safe morphological operations
        final = apply_edge_safe_morphology(denoised)

        self.log.debug(
            "Adaptive preprocessing complete",
            original_shape=image.shape,
            final_shape=final.shape,
        )
        return final


# =============================================================================
# Strategy Registry
# =============================================================================


class StrategyRegistry:
    """Registry for managing preprocessing strategies."""

    def __init__(self):
        self._strategies: Dict[str, PreprocessingStrategy] = {}
        self.log = structlog.get_logger(__name__)

    def register(self, strategy: PreprocessingStrategy) -> None:
        """Register a preprocessing strategy."""
        if strategy.is_available():
            self._strategies[strategy.name] = strategy
            self.log.debug(
                "Registered strategy",
                name=strategy.name,
                priority=strategy.priority,
            )
        else:
            self.log.warning(
                "Strategy unavailable (missing dependencies)",
                name=strategy.name,
            )

    def get(self, name: str) -> Optional[PreprocessingStrategy]:
        """Get a strategy by name."""
        return self._strategies.get(name)

    def get_all(self) -> List[PreprocessingStrategy]:
        """Get all available strategies sorted by priority."""
        return sorted(self._strategies.values(), key=lambda s: s.priority)

    def get_names(self) -> List[str]:
        """Get names of all available strategies sorted by priority."""
        return [s.name for s in self.get_all()]

    def __contains__(self, name: str) -> bool:
        return name in self._strategies

    def __len__(self) -> int:
        return len(self._strategies)


# =============================================================================
# Default Registry Factory
# =============================================================================


def create_default_registry() -> StrategyRegistry:
    """Create and populate the default strategy registry."""
    registry = StrategyRegistry()

    # Register all strategies
    registry.register(OptimizedStrategy())
    registry.register(GrayscaleStrategy())
    registry.register(OtsuStrategy())
    registry.register(BilateralStrategy())
    registry.register(CLAHEStrategy())
    registry.register(AdaptiveThresholdStrategy())

    return registry


# Global default registry instance
_default_registry: Optional[StrategyRegistry] = None


def get_default_registry() -> StrategyRegistry:
    """Get the default strategy registry (singleton)."""
    global _default_registry
    if _default_registry is None:
        _default_registry = create_default_registry()
    return _default_registry
