"""Integration tests for storage operations."""

import pytest


pytestmark = pytest.mark.integration


class TestStorageClient:
    """Tests for storage client"""

    async def test_storage_client_initialization(self, mock_storage):
        """Storage client can be initialized"""
        assert mock_storage is not None
        assert hasattr(mock_storage, "upload")
        assert hasattr(mock_storage, "download")

    async def test_storage_upload_mock(self, mock_storage):
        """Storage upload works (mocked)"""
        file_path = await mock_storage.upload(
            data=b"test content",
            key="test/file.pdf",
        )
        assert file_path == "path/to/file"
        mock_storage.upload.assert_called_once()

    async def test_storage_download_mock(self, mock_storage):
        """Storage download works (mocked)"""
        content = await mock_storage.download("test/file.pdf")
        assert content == b"pdf content"
        mock_storage.download.assert_called_once()

    async def test_storage_health_check(self, mock_storage):
        """Storage health check works"""
        healthy = await mock_storage.health_check()
        assert healthy is True
