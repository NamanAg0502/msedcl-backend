"""Async wrapper for storage operations with Cloudflare R2"""

import hashlib
from typing import Optional
import aioboto3
from botocore.exceptions import ClientError

from src.core.config import settings
from src.core.logging import get_logger
from src.utils.exceptions import StorageException

logger = get_logger(__name__)


class StorageClient:
    """Async client for R2 storage operations"""

    def __init__(self):
        """Initialize async storage client"""
        self.session = aioboto3.Session(
            aws_access_key_id=settings.R2_ACCESS_KEY_ID,
            aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
            region_name="auto",
        )
        self.endpoint_url = f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
        self.bucket_name = settings.R2_BUCKET_NAME
        self.public_url = settings.R2_PUBLIC_URL

    async def upload_pdf(
        self,
        file_content: bytes,
        consumer_id: str,
        bill_number: str,
    ) -> tuple[str, int]:
        """Upload PDF to R2 storage

        Args:
            file_content: PDF file bytes
            consumer_id: Consumer ID (UUID as string)
            bill_number: Bill number

        Returns:
            Tuple of (public_url, file_size)

        Raises:
            StorageException: If upload fails
        """
        try:
            # Generate file key with hash
            file_hash = hashlib.md5(file_content).hexdigest()[:8]
            file_key = f"bills/{consumer_id}/{bill_number}_{file_hash}.pdf"

            async with self.session.client(
                "s3",
                endpoint_url=self.endpoint_url,
            ) as client:
                await client.put_object(
                    Bucket=self.bucket_name,
                    Key=file_key,
                    Body=file_content,
                    ContentType="application/pdf",
                    Metadata={
                        "consumer_id": consumer_id,
                        "bill_number": bill_number,
                    },
                )

            url = f"{self.public_url}/{file_key}"
            file_size = len(file_content)

            logger.info(
                f"PDF uploaded successfully: {bill_number} "
                f"({file_size} bytes) -> {url}"
            )
            return url, file_size

        except ClientError as e:
            logger.error(
                f"Failed to upload PDF {bill_number}: {str(e)}"
            )
            raise StorageException(
                f"Failed to upload PDF {bill_number}: {str(e)}"
            )
        except Exception as e:
            logger.error(
                f"Unexpected error uploading PDF {bill_number}: {str(e)}"
            )
            raise StorageException(
                f"Unexpected error uploading PDF: {str(e)}"
            )

    async def upload_csv(
        self,
        file_content: bytes,
        consumer_id: str,
        filename: str,
    ) -> tuple[str, int]:
        """Upload CSV to R2 storage

        Args:
            file_content: CSV file bytes
            consumer_id: Consumer ID (UUID as string)
            filename: Output filename

        Returns:
            Tuple of (public_url, file_size)

        Raises:
            StorageException: If upload fails
        """
        try:
            file_key = f"exports/{consumer_id}/{filename}"

            async with self.session.client(
                "s3",
                endpoint_url=self.endpoint_url,
            ) as client:
                await client.put_object(
                    Bucket=self.bucket_name,
                    Key=file_key,
                    Body=file_content,
                    ContentType="text/csv",
                    Metadata={
                        "consumer_id": consumer_id,
                    },
                )

            url = f"{self.public_url}/{file_key}"
            file_size = len(file_content)

            logger.info(
                f"CSV uploaded successfully: {filename} "
                f"({file_size} bytes) -> {url}"
            )
            return url, file_size

        except ClientError as e:
            logger.error(f"Failed to upload CSV {filename}: {str(e)}")
            raise StorageException(f"Failed to upload CSV {filename}: {str(e)}")
        except Exception as e:
            logger.error(f"Unexpected error uploading CSV {filename}: {str(e)}")
            raise StorageException(f"Unexpected error uploading CSV: {str(e)}")

    async def delete_pdf(self, file_key: str) -> bool:
        """Delete PDF from R2 storage

        Args:
            file_key: S3 object key (path)

        Returns:
            True if deleted, False otherwise
        """
        try:
            async with self.session.client(
                "s3",
                endpoint_url=self.endpoint_url,
            ) as client:
                await client.delete_object(
                    Bucket=self.bucket_name,
                    Key=file_key,
                )
                logger.info(f"PDF deleted: {file_key}")
                return True

        except ClientError as e:
            logger.error(f"Failed to delete PDF {file_key}: {str(e)}")
            return False

    async def get_presigned_url(
        self,
        file_key: str,
        expiration_seconds: int = 604800,  # 7 days
    ) -> Optional[str]:
        """Get presigned URL for PDF

        Args:
            file_key: S3 object key (path)
            expiration_seconds: URL expiration in seconds

        Returns:
            Presigned URL or None if generation fails
        """
        try:
            async with self.session.client(
                "s3",
                endpoint_url=self.endpoint_url,
            ) as client:
                url = await client.generate_presigned_url(
                    "get_object",
                    Params={"Bucket": self.bucket_name, "Key": file_key},
                    ExpiresIn=expiration_seconds,
                )
                logger.debug(f"Generated presigned URL for {file_key}")
                return url

        except ClientError as e:
            logger.error(f"Failed to generate presigned URL: {str(e)}")
            return None

    async def head_object(self, file_key: str) -> Optional[dict]:
        """Get object metadata without downloading

        Args:
            file_key: S3 object key (path)

        Returns:
            Object metadata dict or None if not found
        """
        try:
            async with self.session.client(
                "s3",
                endpoint_url=self.endpoint_url,
            ) as client:
                response = await client.head_object(
                    Bucket=self.bucket_name,
                    Key=file_key,
                )
                logger.debug(f"Retrieved metadata for {file_key}")
                return response

        except ClientError as e:
            if e.response["Error"]["Code"] == "404":
                logger.debug(f"Object not found: {file_key}")
                return None
            logger.error(f"Failed to get object metadata: {str(e)}")
            return None
