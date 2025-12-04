"""Unit tests for BillService."""

import pytest
from uuid import uuid4
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from src.services.bill import BillService
from src.utils.exceptions import BillNotFoundError


pytestmark = pytest.mark.unit


class TestBillService:
    """Tests for BillService"""

    @pytest.fixture
    def service(self, mock_db_session):
        """Bill service instance"""
        return BillService(mock_db_session)

    async def test_get_bill_by_id_found(self, service, mock_db_session, sample_bill):
        """Get bill by ID when bill exists"""
        # Setup mock
        from src.models.bill import Bill

        mock_bill = MagicMock(spec=Bill)
        mock_bill.id = sample_bill["id"]
        mock_bill.bill_month = sample_bill["bill_month"]

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_bill
        mock_db_session.execute = AsyncMock(return_value=mock_result)

        # Test
        result = await service.get_bill_by_id(sample_bill["id"])

        # Assert
        assert result.id == sample_bill["id"]
        mock_db_session.execute.assert_called_once()

    async def test_get_bill_by_id_not_found(self, service, mock_db_session):
        """Get bill by ID when bill doesn't exist"""
        # Setup mock
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db_session.execute = AsyncMock(return_value=mock_result)

        # Test & Assert
        with pytest.raises(BillNotFoundError):
            await service.get_bill_by_id(uuid4())
