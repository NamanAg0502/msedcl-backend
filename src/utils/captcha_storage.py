"""CAPTCHA image storage utilities for organized file management"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import structlog

logger = structlog.get_logger()


class CaptchaStorage:
    """Manage CAPTCHA image storage in a structured nested format."""

    # Directory structure:
    # data/captcha/
    #   ├── original/       # Original CAPTCHA images as extracted
    #   ├── preprocessed/   # Preprocessed CAPTCHA images
    #   └── logs/           # Metadata logs for each CAPTCHA attempt

    def __init__(self, base_dir: Optional[Path] = None):
        """
        Initialize CAPTCHA storage.

        Args:
            base_dir: Base data directory (defaults to backend root/data)
        """
        if base_dir is None:
            # Get backend root (go up from src/)
            # Path hierarchy: src/utils/captcha_storage.py -> src -> backend
            src_path = Path(__file__).parent.parent
            backend_root = src_path.parent
            base_dir = backend_root / "data"

        self.base_dir = base_dir
        self.captcha_dir = self.base_dir / "captcha"
        self.original_dir = self.captcha_dir / "original"
        self.preprocessed_dir = self.captcha_dir / "preprocessed"
        self.logs_dir = self.captcha_dir / "logs"
        self.debug_dir = self.captcha_dir / "debug"  # NEW: Debug images directory

        # Create directories if they don't exist
        self._ensure_directories()

    def _ensure_directories(self) -> None:
        """Create directory structure if it doesn't exist."""
        self.original_dir.mkdir(parents=True, exist_ok=True)
        self.preprocessed_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.debug_dir.mkdir(parents=True, exist_ok=True)  # NEW: Create debug directory

        logger.debug(
            "CAPTCHA storage directories ensured",
            original_dir=str(self.original_dir),
            preprocessed_dir=str(self.preprocessed_dir),
            logs_dir=str(self.logs_dir),
            debug_dir=str(self.debug_dir),
        )

    def get_session_id(self) -> str:
        """Generate unique session ID based on timestamp."""
        return datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]

    def save_original(
        self, image_bytes: bytes, session_id: Optional[str] = None
    ) -> Path:
        """
        Save original CAPTCHA image.

        Args:
            image_bytes: Image data as bytes
            session_id: Unique session identifier (auto-generated if not provided)

        Returns:
            Path to saved image
        """
        if session_id is None:
            session_id = self.get_session_id()

        file_path = self.original_dir / f"{session_id}_original.png"

        try:
            file_path.write_bytes(image_bytes)
            logger.debug(
                "Saved original CAPTCHA image",
                path=str(file_path),
                session_id=session_id,
            )
            return file_path
        except Exception as e:
            logger.error(
                "Failed to save original CAPTCHA image",
                error=str(e),
                path=str(file_path),
            )
            raise

    def save_preprocessed(self, image_bytes: bytes, session_id: str) -> Path:
        """
        Save preprocessed CAPTCHA image.

        Args:
            image_bytes: Preprocessed image data as bytes
            session_id: Unique session identifier

        Returns:
            Path to saved image
        """
        file_path = self.preprocessed_dir / f"{session_id}_preprocessed.png"

        try:
            file_path.write_bytes(image_bytes)
            logger.debug(
                "Saved preprocessed CAPTCHA image",
                path=str(file_path),
                session_id=session_id,
            )
            return file_path
        except Exception as e:
            logger.error(
                "Failed to save preprocessed CAPTCHA image",
                error=str(e),
                path=str(file_path),
            )
            raise

    def save_debug(self, session_id: str, stage_name: str, image_bytes: bytes) -> Path:
        """
        Save debug image for a specific preprocessing stage.

        Args:
            session_id: Unique session identifier
            stage_name: Name of the preprocessing stage (e.g., "1_upscaled", "2_grayscale")
            image_bytes: Image data as bytes

        Returns:
            Path to saved debug image
        """
        file_path = self.debug_dir / f"{session_id}_{stage_name}.png"

        try:
            file_path.write_bytes(image_bytes)
            logger.debug(
                f"Saved debug image: {stage_name}",
                path=str(file_path),
                session_id=session_id,
            )
            return file_path
        except Exception as e:
            logger.error(
                f"Failed to save debug image: {stage_name}",
                error=str(e),
                path=str(file_path),
            )
            raise

    def save_log(
        self,
        session_id: str,
        original_text: Optional[str] = None,
        cleaned_text: Optional[str] = None,
        confidence: Optional[float] = None,
        error: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> Path:
        """
        Save CAPTCHA solving attempt metadata.

        Args:
            session_id: Unique session identifier
            original_text: Raw OCR text
            cleaned_text: Post-processed text
            confidence: OCR confidence score
            error: Error message if solving failed
            metadata: Additional metadata dict

        Returns:
            Path to saved log file
        """
        file_path = self.logs_dir / f"{session_id}_log.json"

        log_data = {
            "session_id": session_id,
            "timestamp": datetime.now().isoformat(),
            "original_text": original_text,
            "cleaned_text": cleaned_text,
            "confidence": confidence,
            "error": error,
            "metadata": metadata or {},
        }

        try:
            with open(file_path, "w") as f:
                json.dump(log_data, f, indent=2)
            logger.debug(
                "Saved CAPTCHA log", path=str(file_path), session_id=session_id
            )
            return file_path
        except Exception as e:
            logger.error(
                "Failed to save CAPTCHA log", error=str(e), path=str(file_path)
            )
            raise

    def cleanup_old_files(self, days: int = 7) -> None:
        """
        Clean up CAPTCHA files older than specified days.

        Args:
            days: Number of days to keep files (default: 7)
        """
        import time

        now = time.time()
        cutoff = now - (days * 86400)  # Convert days to seconds

        cleanup_count = 0
        for directory in [
            self.original_dir,
            self.preprocessed_dir,
            self.logs_dir,
            self.debug_dir,
        ]:
            for file_path in directory.glob("*"):
                if file_path.is_file():
                    mtime = file_path.stat().st_mtime
                    if mtime < cutoff:
                        try:
                            file_path.unlink()
                            cleanup_count += 1
                        except Exception as e:
                            logger.warning(
                                "Failed to delete old file",
                                path=str(file_path),
                                error=str(e),
                            )

        logger.info(
            "CAPTCHA cleanup completed",
            files_deleted=cleanup_count,
            retention_days=days,
        )

    def get_stats(self) -> dict:
        """Get storage statistics."""

        def count_files(directory: Path) -> int:
            return len(list(directory.glob("*")))

        return {
            "original_count": count_files(self.original_dir),
            "preprocessed_count": count_files(self.preprocessed_dir),
            "logs_count": count_files(self.logs_dir),
            "debug_count": count_files(self.debug_dir),
            "base_dir": str(self.base_dir),
        }

    def cleanup_all_images(self) -> int:
        """
        Clean up all CAPTCHA images and logs from all directories.

        This should be called after successful CAPTCHA validation to free up disk space.

        Returns:
            Number of files deleted
        """
        cleanup_count = 0
        directories = [
            self.original_dir,
            self.preprocessed_dir,
            self.logs_dir,
            self.debug_dir,
        ]

        for directory in directories:
            for file_path in directory.glob("*"):
                if file_path.is_file():
                    try:
                        file_path.unlink()
                        cleanup_count += 1
                    except Exception as e:
                        logger.warning(
                            "Failed to delete file", path=str(file_path), error=str(e)
                        )

        logger.info("CAPTCHA cleanup completed", files_deleted=cleanup_count)
        return cleanup_count
