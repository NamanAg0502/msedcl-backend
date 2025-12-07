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
        # Setup mock
        from src.models.task_log import TaskLog

        mock_task = MagicMock(spec=TaskLog)
        mock_task.id = sample_job["id"]
        mock_task.type = sample_job["type"]

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_task
        mock_db_session.execute = AsyncMock(return_value=mock_result)

        # Test
        result = await service.get_job_by_id(sample_job["id"])

        # Assert
        assert result.id == sample_job["id"]
        mock_db_session.execute.assert_called_once()

    async def test_get_job_by_id_not_found(self, service, mock_db_session):
        """Get job by ID when job doesn't exist"""
        # Setup mock
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db_session.execute = AsyncMock(return_value=mock_result)

        # Test & Assert
        with pytest.raises(JobNotFoundError):
            await service.get_job_by_id(uuid4())
