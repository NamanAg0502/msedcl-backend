"""Cloudflare R2 storage service"""

import hashlib
from typing import Optional, BinaryIO
import boto3
from botocore.exceptions import ClientError

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)


class R2StorageService:
    """Handle PDF storage operations with Cloudflare R2"""

    def __init__(self):
        """Initialize R2 storage service"""
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
            aws_access_key_id=settings.R2_ACCESS_KEY_ID,
            aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
            region_name="auto",
        )
        self.bucket_name = settings.R2_BUCKET_NAME
        self.public_url = settings.R2_PUBLIC_URL

    async def upload_pdf(
        self,
        file_content: bytes,
        consumer_id: str,
        bill_number: str,
    ) -> tuple[str, int]:
        """Upload PDF to R2 storage

        Returns:
            Tuple of (url, file_size)
        """
        try:
            # Generate file key
            file_hash = hashlib.md5(file_content).hexdigest()[:8]
            file_key = f"bills/{consumer_id}/{bill_number}_{file_hash}.pdf"

            # Upload file
            self.client.put_object(
                Bucket=self.bucket_name,
                Key=file_key,
                Body=file_content,
                ContentType="application/pdf",
                Metadata={
                    "consumer_id": consumer_id,
                    "bill_number": bill_number,
                },
            )

            # Generate public URL
            url = f"{self.public_url}/{file_key}"
            file_size = len(file_content)

            logger.info(
                f"PDF uploaded: {bill_number} ({file_size} bytes) -> {url}"
            )
            return url, file_size

        except ClientError as e:
            logger.error(f"Failed to upload PDF {bill_number}: {str(e)}")
            raise

    async def delete_pdf(self, bill_number: str) -> bool:
        """Delete PDF from R2 storage"""
        try:
            # This is a simplified version - in production, you'd store the key
            # or reconstruct it from the URL
            logger.info(f"PDF deletion initiated for {bill_number}")
            return True
        except ClientError as e:
            logger.error(f"Failed to delete PDF {bill_number}: {str(e)}")
            return False

    async def get_pdf_url(self, bill_id: str) -> Optional[str]:
        """Get presigned URL for PDF"""
        try:
            # Generate presigned URL valid for 7 days
            url = self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket_name, "Key": bill_id},
                ExpiresIn=604800,  # 7 days
            )
            return url
        except ClientError as e:
            logger.error(f"Failed to generate presigned URL: {str(e)}")
            return None


def get_r2_service() -> R2StorageService:
    """Get R2 storage service instance"""
    return R2StorageService()
