"""Supabase Storage client for bill uploads"""

from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

import structlog
from supabase import Client, create_client

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)


class SupabaseStorageClient:
    """
    Client for interacting with Supabase Storage.

    Handles bill HTML uploads and URL generation.
    """

    def __init__(self):
        """Initialize Supabase storage client."""
        self.supabase_url = settings.SUPABASE_URL
        self.supabase_key = settings.SUPABASE_SERVICE_KEY or settings.SUPABASE_KEY
        self.bucket_name = "bills"  # Supabase bucket name for bills
        self.client: Optional[Client] = None
        self.log = structlog.get_logger(__name__)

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
            self.log.info("Supabase client initialized")

        return self.client

    def _get_storage_path(self, consumer_id: UUID, bill_month: datetime, file_type: str = "html") -> str:
        """Generate storage path for bill.

        Format: {consumer_id}/{YYYY-MM}.{file_type}

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month date
            file_type: File type (html or pdf)

        Returns:
            Storage path string
        """
        month_str = bill_month.strftime("%Y-%m")
        return f"{consumer_id}/{month_str}.{file_type}"

    async def upload_bill_html(
        self,
        consumer_id: UUID,
        bill_month: datetime,
        html_content: str,
    ) -> str:
        """Upload bill HTML to Supabase Storage.

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month (first day of month)
            html_content: Bill HTML content as string

        Returns:
            Storage path (e.g., "uuid/2024-01.html")

        Raises:
            Exception: If upload fails
        """
        try:
            client = self._get_client()
            storage_path = self._get_storage_path(consumer_id, bill_month)

            self.log.info(
                "Uploading bill HTML to Supabase",
                consumer_id=str(consumer_id),
                bill_month=bill_month.strftime("%Y-%m"),
                storage_path=storage_path,
                size_bytes=len(html_content),
            )

            # Convert string to bytes
            html_bytes = html_content.encode("utf-8")

            # Upload to Supabase Storage
            # Using upsert to overwrite if file exists
            response = client.storage.from_(self.bucket_name).upload(
                path=storage_path,
                file=html_bytes,
                file_options={
                    "content-type": "text/html",
                    "upsert": "true",  # Overwrite if exists
                },
            )

            self.log.info(
                "Bill HTML uploaded successfully",
                storage_path=storage_path,
                size_bytes=len(html_bytes),
            )

            return storage_path

        except Exception as e:
            self.log.error(
                "Failed to upload bill HTML to Supabase",
                consumer_id=str(consumer_id),
                bill_month=bill_month.strftime("%Y-%m"),
                error=str(e),
                exc_info=True,
            )
            raise Exception(f"Supabase upload failed: {str(e)}")

    async def upload_bill_pdf(
        self,
        consumer_id: UUID,
        bill_month: datetime,
        pdf_content: bytes,
    ) -> str:
        """Upload bill PDF to Supabase Storage.

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month (first day of month)
            pdf_content: Bill PDF content as bytes

        Returns:
            Storage path (e.g., "uuid/2024-01.pdf")

        Raises:
            Exception: If upload fails
        """
        try:
            client = self._get_client()
            storage_path = self._get_storage_path(consumer_id, bill_month, file_type="pdf")

            self.log.info(
                "Uploading bill PDF to Supabase",
                consumer_id=str(consumer_id),
                bill_month=bill_month.strftime("%Y-%m"),
                storage_path=storage_path,
                size_bytes=len(pdf_content),
            )

            # Upload to Supabase Storage
            # Using upsert to overwrite if file exists
            response = client.storage.from_(self.bucket_name).upload(
                path=storage_path,
                file=pdf_content,
                file_options={
                    "content-type": "application/pdf",
                    "upsert": "true",  # Overwrite if exists
                },
            )

            self.log.info(
                "Bill PDF uploaded successfully",
                storage_path=storage_path,
                size_bytes=len(pdf_content),
            )

            return storage_path

        except Exception as e:
            self.log.error(
                "Failed to upload bill PDF to Supabase",
                consumer_id=str(consumer_id),
                bill_month=bill_month.strftime("%Y-%m"),
                error=str(e),
                exc_info=True,
            )
            raise Exception(f"Supabase PDF upload failed: {str(e)}")

    async def upload_csv(
        self,
        consumer_id: str,
        filename: str,
        csv_content: bytes,
    ) -> tuple[str, str]:
        """Upload CSV export to Supabase Storage.

        Args:
            consumer_id: Consumer UUID as string
            filename: CSV filename
            csv_content: CSV content as bytes

        Returns:
            Tuple of (storage_path, public_url)

        Raises:
            Exception: If upload fails
        """
        try:
            client = self._get_client()
            storage_path = f"exports/{consumer_id}/{filename}"

            self.log.info(
                "Uploading CSV to Supabase",
                consumer_id=consumer_id,
                filename=filename,
                storage_path=storage_path,
                size_bytes=len(csv_content),
            )

            # Upload to Supabase Storage
            response = client.storage.from_(self.bucket_name).upload(
                path=storage_path,
                file=csv_content,
                file_options={
                    "content-type": "text/csv",
                    "upsert": "true",
                },
            )

            # Get public URL
            public_url = client.storage.from_(self.bucket_name).get_public_url(
                storage_path
            )

            self.log.info(
                "CSV uploaded successfully",
                storage_path=storage_path,
                public_url=public_url,
                size_bytes=len(csv_content),
            )

            return storage_path, public_url

        except Exception as e:
            self.log.error(
                "Failed to upload CSV to Supabase",
                consumer_id=consumer_id,
                filename=filename,
                error=str(e),
                exc_info=True,
            )
            raise Exception(f"Supabase CSV upload failed: {str(e)}")

    async def get_public_url(self, storage_path: str) -> str:
        """Get public URL for bill file.

        Args:
            storage_path: Storage path (e.g., "uuid/2024-01.html")

        Returns:
            Public URL string

        Raises:
            Exception: If URL generation fails
        """
        try:
            client = self._get_client()

            # Get public URL
            public_url = client.storage.from_(self.bucket_name).get_public_url(
                storage_path
            )

            self.log.debug(
                "Generated public URL",
                storage_path=storage_path,
                url=public_url,
            )

            return public_url

        except Exception as e:
            self.log.error(
                "Failed to generate public URL",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            raise Exception(f"Failed to generate public URL: {str(e)}")

    async def create_signed_url(
        self, storage_path: str, expires_in: int = 3600
    ) -> str:
        """Create signed URL for bill file (for private access).

        Args:
            storage_path: Storage path (e.g., "uuid/2024-01.html")
            expires_in: URL expiration time in seconds (default: 1 hour)

        Returns:
            Signed URL string

        Raises:
            Exception: If URL generation fails
        """
        try:
            client = self._get_client()

            # Create signed URL
            response = client.storage.from_(self.bucket_name).create_signed_url(
                path=storage_path,
                expires_in=expires_in,
            )

            signed_url = response.get("signedURL")

            if not signed_url:
                raise Exception("Signed URL not returned from Supabase")

            self.log.debug(
                "Generated signed URL",
                storage_path=storage_path,
                expires_in=expires_in,
                url=signed_url,
            )

            return signed_url

        except Exception as e:
            self.log.error(
                "Failed to create signed URL",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            raise Exception(f"Failed to create signed URL: {str(e)}")

    async def delete_bill(self, storage_path: str) -> bool:
        """Delete bill file from storage.

        Args:
            storage_path: Storage path (e.g., "uuid/2024-01.html")

        Returns:
            True if deleted successfully

        Raises:
            Exception: If deletion fails
        """
        try:
            client = self._get_client()

            self.log.info("Deleting bill from Supabase", storage_path=storage_path)

            # Delete file
            client.storage.from_(self.bucket_name).remove([storage_path])

            self.log.info("Bill deleted successfully", storage_path=storage_path)

            return True

        except Exception as e:
            self.log.error(
                "Failed to delete bill",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            raise Exception(f"Failed to delete bill: {str(e)}")

    async def list_bills(self, consumer_id: UUID) -> list[dict]:
        """List all bills for a consumer.

        Args:
            consumer_id: Consumer UUID

        Returns:
            List of file metadata dictionaries

        Raises:
            Exception: If listing fails
        """
        try:
            client = self._get_client()

            self.log.info("Listing bills for consumer", consumer_id=str(consumer_id))

            # List files in consumer directory
            response = client.storage.from_(self.bucket_name).list(
                path=str(consumer_id)
            )

            self.log.info(
                "Bills listed successfully",
                consumer_id=str(consumer_id),
                count=len(response),
            )

            return response

        except Exception as e:
            self.log.error(
                "Failed to list bills",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise Exception(f"Failed to list bills: {str(e)}")

    async def download_file(self, storage_path: str) -> Optional[bytes]:
        """Download file from Supabase Storage.

        Args:
            storage_path: Storage path (e.g., "uuid/2024-01.pdf")

        Returns:
            File content as bytes, or None if download fails

        Raises:
            Exception: If download fails
        """
        try:
            client = self._get_client()

            self.log.info("Downloading file from Supabase", storage_path=storage_path)

            # Download file
            response = client.storage.from_(self.bucket_name).download(storage_path)

            self.log.info(
                "File downloaded successfully",
                storage_path=storage_path,
                size_bytes=len(response) if response else 0,
            )

            return response

        except Exception as e:
            self.log.error(
                "Failed to download file",
                storage_path=storage_path,
                error=str(e),
                exc_info=True,
            )
            return None


# Global storage client instance
storage_client = SupabaseStorageClient()
