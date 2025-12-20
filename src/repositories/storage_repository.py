"""Storage repository for bill PDF uploads.

This module provides an abstract storage interface with concrete implementations
for different storage backends (Supabase for dev, R2 for production).
"""

import hashlib
from abc import ABC, abstractmethod
from datetime import date, datetime
from pathlib import Path
from typing import Optional
from uuid import UUID

import structlog
from supabase import Client, create_client

from src.core.config import settings


class StorageRepository(ABC):
    """Abstract storage repository for bill PDF uploads."""

    def __init__(self):
        """Initialize repository with logger."""
        self.log = structlog.get_logger(self.__class__.__name__)

    @abstractmethod
    async def upload_bill_pdf(
        self,
        consumer_id: UUID,
        bill_month: date,
        pdf_content: bytes,
    ) -> str:
        """Upload bill PDF to storage.

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month (first day of month)
            pdf_content: PDF file content as bytes

        Returns:
            Storage path or URL (e.g., "bills/uuid/2025-10.pdf" or full URL)

        Raises:
            Exception: If upload fails
        """
        pass

    @abstractmethod
    async def download_bill_pdf(self, storage_path: str) -> bytes:
        """Download bill PDF from storage.

        Args:
            storage_path: Storage path or URL returned from upload

        Returns:
            PDF file content as bytes

        Raises:
            Exception: If download fails
        """
        pass

    @abstractmethod
    async def delete_bill_pdf(self, storage_path: str) -> bool:
        """Delete bill PDF from storage.

        Args:
            storage_path: Storage path or URL returned from upload

        Returns:
            True if deleted successfully, False if not found

        Raises:
            Exception: If delete fails
        """
        pass


class SupabaseStorageRepository(StorageRepository):
    """Supabase storage implementation for development/staging environments."""

    BUCKET_NAME = "bills"

    def __init__(self):
        """Initialize Supabase storage client."""
        super().__init__()
        self.supabase_url = settings.SUPABASE_URL
        self.supabase_key = settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_KEY
        self.client: Optional[Client] = None

    def _get_client(self) -> Client:
        """Get or create Supabase client.

        Returns:
            Supabase client instance

        Raises:
            ValueError: If Supabase credentials not configured
        """
        if not self.supabase_url or not self.supabase_key:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_KEY/SUPABASE_SERVICE_KEY must be set"
            )

        if not self.client:
            self.client = create_client(self.supabase_url, self.supabase_key)
            self.log.info("Supabase storage client initialized")

        return self.client

    def _get_storage_path(self, consumer_id: UUID, bill_month: date) -> str:
        """Generate storage path for bill PDF.

        Format: {consumer_id}/{YYYY-MM}.pdf

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month date

        Returns:
            Storage path string
        """
        month_str = bill_month.strftime("%Y-%m")
        return f"{consumer_id}/{month_str}.pdf"

    async def upload_bill_pdf(
        self,
        consumer_id: UUID,
        bill_month: date,
        pdf_content: bytes,
    ) -> str:
        """Upload bill PDF to Supabase Storage.

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month
            pdf_content: PDF file content as bytes

        Returns:
            Storage path (e.g., "uuid/2024-01.pdf")

        Raises:
            Exception: If upload fails
        """
        try:
            client = self._get_client()
            storage_path = self._get_storage_path(consumer_id, bill_month)

            self.log.info(
                "Uploading bill PDF to Supabase",
                consumer_id=str(consumer_id),
                bill_month=bill_month.strftime("%Y-%m"),
                storage_path=storage_path,
                size_bytes=len(pdf_content),
            )

            # Upload to Supabase storage
            # Note: Supabase uses synchronous API, but we wrap in async function
            response = client.storage.from_(self.BUCKET_NAME).upload(
                path=storage_path,
                file=pdf_content,
                file_options={
                    "content-type": "application/pdf",
                    "upsert": "true",  # Overwrite if exists
                },
            )

            self.log.info(
                "PDF uploaded to Supabase successfully",
                storage_path=storage_path,
            )

            return storage_path

        except Exception as e:
            self.log.error(
                "Failed to upload PDF to Supabase",
                consumer_id=str(consumer_id),
                bill_month=bill_month.strftime("%Y-%m"),
                error=str(e),
                exc_info=True,
            )
            raise

    async def download_bill_pdf(self, storage_path: str) -> bytes:
        """Download bill PDF from Supabase Storage.

        Args:
            storage_path: Storage path (e.g., "uuid/2024-01.pdf")

        Returns:
            PDF file content as bytes

        Raises:
            Exception: If download fails
        """
        try:
            client = self._get_client()

            self.log.info(
                "Downloading bill PDF from Supabase",
                storage_path=storage_path,
            )

            # Download from Supabase storage
            response = client.storage.from_(self.BUCKET_NAME).download(storage_path)

            self.log.info(
                "PDF downloaded from Supabase successfully",
                storage_path=storage_path,
                size_bytes=len(response),
            )

            return response

        except Exception as e:
            self.log.error(
                "Failed to download PDF from Supabase",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            raise

    async def delete_bill_pdf(self, storage_path: str) -> bool:
        """Delete bill PDF from Supabase Storage.

        Args:
            storage_path: Storage path (e.g., "uuid/2024-01.pdf")

        Returns:
            True if deleted successfully, False if not found

        Raises:
            Exception: If delete fails
        """
        try:
            client = self._get_client()

            self.log.info(
                "Deleting bill PDF from Supabase",
                storage_path=storage_path,
            )

            # Delete from Supabase storage
            response = client.storage.from_(self.BUCKET_NAME).remove([storage_path])

            self.log.info(
                "PDF deleted from Supabase successfully",
                storage_path=storage_path,
            )

            return True

        except Exception as e:
            self.log.error(
                "Failed to delete PDF from Supabase",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            raise


class R2StorageRepository(StorageRepository):
    """Cloudflare R2 storage implementation for production environments."""

    def __init__(self):
        """Initialize R2 storage client."""
        super().__init__()

        try:
            import boto3

            self.client = boto3.client(
                "s3",
                endpoint_url=f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
                aws_access_key_id=settings.R2_ACCESS_KEY_ID,
                aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
                region_name="auto",
            )
            self.bucket_name = settings.R2_BUCKET_NAME
            self.public_url = settings.R2_PUBLIC_URL

            self.log.info("R2 storage client initialized")

        except ImportError:
            self.log.error("boto3 not installed - R2 storage unavailable")
            raise
        except Exception as e:
            self.log.error("Failed to initialize R2 client", error=str(e))
            raise

    async def upload_bill_pdf(
        self,
        consumer_id: UUID,
        bill_month: date,
        pdf_content: bytes,
    ) -> str:
        """Upload bill PDF to Cloudflare R2.

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month
            pdf_content: PDF file content as bytes

        Returns:
            Public URL to the uploaded PDF

        Raises:
            Exception: If upload fails
        """
        try:
            # Generate file key with hash for uniqueness
            file_hash = hashlib.md5(pdf_content).hexdigest()[:8]
            month_str = bill_month.strftime("%Y-%m")
            file_key = f"bills/{consumer_id}/{month_str}_{file_hash}.pdf"

            self.log.info(
                "Uploading bill PDF to R2",
                consumer_id=str(consumer_id),
                bill_month=month_str,
                file_key=file_key,
                size_bytes=len(pdf_content),
            )

            # Upload to R2
            self.client.put_object(
                Bucket=self.bucket_name,
                Key=file_key,
                Body=pdf_content,
                ContentType="application/pdf",
                Metadata={
                    "consumer_id": str(consumer_id),
                    "bill_month": month_str,
                },
            )

            # Generate public URL
            url = f"{self.public_url}/{file_key}"

            self.log.info(
                "PDF uploaded to R2 successfully",
                file_key=file_key,
                url=url,
            )

            return url

        except Exception as e:
            self.log.error(
                "Failed to upload PDF to R2",
                consumer_id=str(consumer_id),
                bill_month=bill_month.strftime("%Y-%m"),
                error=str(e),
                exc_info=True,
            )
            raise

    async def download_bill_pdf(self, storage_path: str) -> bytes:
        """Download bill PDF from Cloudflare R2.

        Args:
            storage_path: Storage path or URL (full URL or key)

        Returns:
            PDF file content as bytes

        Raises:
            Exception: If download fails
        """
        try:
            # Extract key from URL if full URL is provided
            if storage_path.startswith("http"):
                # URL format: {public_url}/{file_key}
                file_key = storage_path.replace(f"{self.public_url}/", "")
            else:
                file_key = storage_path

            self.log.info(
                "Downloading bill PDF from R2",
                file_key=file_key,
            )

            # Download from R2
            response = self.client.get_object(
                Bucket=self.bucket_name,
                Key=file_key,
            )

            pdf_content = response["Body"].read()

            self.log.info(
                "PDF downloaded from R2 successfully",
                file_key=file_key,
                size_bytes=len(pdf_content),
            )

            return pdf_content

        except Exception as e:
            self.log.error(
                "Failed to download PDF from R2",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            raise

    async def delete_bill_pdf(self, storage_path: str) -> bool:
        """Delete bill PDF from Cloudflare R2.

        Args:
            storage_path: Storage path or URL (full URL or key)

        Returns:
            True if deleted successfully, False if not found

        Raises:
            Exception: If delete fails
        """
        try:
            # Extract key from URL if full URL is provided
            if storage_path.startswith("http"):
                # URL format: {public_url}/{file_key}
                file_key = storage_path.replace(f"{self.public_url}/", "")
            else:
                file_key = storage_path

            self.log.info(
                "Deleting bill PDF from R2",
                file_key=file_key,
            )

            # Delete from R2
            self.client.delete_object(
                Bucket=self.bucket_name,
                Key=file_key,
            )

            self.log.info(
                "PDF deleted from R2 successfully",
                file_key=file_key,
            )

            return True

        except Exception as e:
            self.log.error(
                "Failed to delete PDF from R2",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            raise


def get_storage_repository() -> StorageRepository:
    """Factory function to get appropriate storage repository based on environment.

    Returns:
        StorageRepository instance (Supabase for dev, R2 for production)
    """
    if settings.ENVIRONMENT == "production":
        return R2StorageRepository()
    else:
        return SupabaseStorageRepository()
