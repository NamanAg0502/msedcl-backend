"""Unit tests for JobService."""

import pytest
from uuid import uuid4
from unittest.mock import AsyncMock, MagicMock

from src.services.job import JobService
from src.models.enums import JobType, JobStatus
from src.utils.exceptions import JobNotFoundError


pytestmark = pytest.mark.unit


class TestJobService:
    """Tests for JobService"""

    @pytest.fixture
    def service(self, mock_db_session):
        """Job service instance"""
        return JobService(mock_db_session)

    async def test_get_job_by_id_found(self, service, mock_db_session, sample_job):
        """Get job by ID when job exists"""
        # Setup mock - JobService now uses JobRepository which returns dicts
        # Mock the repository's get_job method
        service.repo.get_job = AsyncMock(return_value=sample_job)

        # Test
        result = await service.get_job_by_id(sample_job["id"])

        # Assert
        assert result.id == sample_job["id"]
        service.repo.get_job.assert_called_once_with(sample_job["id"])

    async def test_get_job_by_id_not_found(self, service, mock_db_session):
        """Get job by ID when job doesn't exist"""
        # Setup mock - JobService now uses JobRepository
        service.repo.get_job = AsyncMock(return_value=None)

        # Test & Assert
        with pytest.raises(JobNotFoundError):
            await service.get_job_by_id(uuid4())
