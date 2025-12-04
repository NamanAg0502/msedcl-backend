"""Unit tests for Pydantic schemas."""

import pytest
from uuid import uuid4
from datetime import date, datetime
from decimal import Decimal

from src.schemas.consumer import ConsumerCreate, ConsumerResponse
from src.schemas.bill import BillResponse
from src.schemas.job import JobCreate
from src.models.enums import JobType, JobStatus


class TestConsumerSchemas:
    """Tests for consumer schemas"""

    def test_consumer_create_valid(self):
        """Valid consumer ID is accepted"""
        data = ConsumerCreate(
            msedcl_consumer_id="123456789012",
            user_id=uuid4(),
        )
        assert data.msedcl_consumer_id == "123456789012"

    def test_consumer_create_strips_whitespace(self):
        """Whitespace is stripped from consumer ID"""
        data = ConsumerCreate(
            msedcl_consumer_id="  123456789012  ",
            user_id=uuid4(),
        )
        assert data.msedcl_consumer_id == "123456789012"

    def test_consumer_create_uppercase(self):
        """Consumer ID is converted to uppercase"""
        data = ConsumerCreate(
            msedcl_consumer_id="abc123",
            user_id=uuid4(),
        )
        assert data.msedcl_consumer_id == "ABC123"

    def test_consumer_create_rejects_short_id(self):
        """Short consumer ID is rejected"""
        with pytest.raises(ValueError):
            ConsumerCreate(
                msedcl_consumer_id="1234",
                user_id=uuid4(),
            )

    def test_consumer_create_rejects_special_chars(self):
        """Special characters in consumer ID are rejected"""
        with pytest.raises(ValueError):
            ConsumerCreate(
                msedcl_consumer_id="1234-5678-90",
                user_id=uuid4(),
            )

    def test_consumer_response_serialization(self):
        """ConsumerResponse serializes correctly"""
        consumer = ConsumerResponse(
            id=uuid4(),
            msedcl_consumer_id="123456789012",
            status="active",
            created_at=datetime.utcnow(),
        )
        data = consumer.model_dump()
        assert data["msedcl_consumer_id"] == "123456789012"


class TestBillSchemas:
    """Tests for bill schemas"""

    def test_bill_response_serialization(self):
        """BillResponse serializes correctly"""
        bill = BillResponse(
            id=uuid4(),
            bill_month=date(2024, 1, 1),
            bill_number="BILL123",
            amount=Decimal("1234.56"),
            due_date=date(2024, 1, 15),
            download_url="https://example.com/bill.pdf",
            downloaded_at=datetime.utcnow(),
        )
        data = bill.model_dump()
        assert data["amount"] == Decimal("1234.56")

    def test_bill_response_validates_bill_month(self):
        """BillResponse validates bill_month is first day of month"""
        with pytest.raises(ValueError):
            BillResponse(
                id=uuid4(),
                bill_month=date(2024, 1, 15),  # Not first day
                download_url="https://example.com/bill.pdf",
                downloaded_at=datetime.utcnow(),
            )

    def test_bill_response_validates_amount_decimal_places(self):
        """BillResponse validates amount has max 2 decimal places"""
        with pytest.raises(ValueError):
            BillResponse(
                id=uuid4(),
                bill_month=date(2024, 1, 1),
                amount=Decimal("1234.567"),  # Too many decimal places
                download_url="https://example.com/bill.pdf",
                downloaded_at=datetime.utcnow(),
            )

    def test_bill_response_validates_amount_positive(self):
        """BillResponse validates amount is positive"""
        with pytest.raises(ValueError):
            BillResponse(
                id=uuid4(),
                bill_month=date(2024, 1, 1),
                amount=Decimal("-100.00"),
                download_url="https://example.com/bill.pdf",
                downloaded_at=datetime.utcnow(),
            )


class TestJobSchemas:
    """Tests for job schemas"""

    def test_job_create_sets_priority(self):
        """JobCreate allows setting priority"""
        job = JobCreate(
            type=JobType.REGISTRATION,
            consumer_id=uuid4(),
            priority=10,
        )
        assert job.priority == 10

    def test_job_create_default_priority(self):
        """JobCreate has default priority"""
        job = JobCreate(
            type=JobType.REGISTRATION,
            consumer_id=uuid4(),
        )
        assert job.priority == 1

    def test_job_create_validates_priority_min(self):
        """JobCreate validates priority is at least 1"""
        with pytest.raises(ValueError):
            JobCreate(
                type=JobType.REGISTRATION,
                consumer_id=uuid4(),
                priority=0,
            )
