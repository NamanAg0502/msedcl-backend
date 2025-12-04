"""Integration tests for database operations."""

import pytest
from uuid import uuid4
from datetime import datetime

from src.models.consumer import Consumer
from src.schemas.consumer import ConsumerCreate


pytestmark = pytest.mark.integration


class TestDatabaseConnection:
    """Tests for database connectivity"""

    async def test_database_session_works(self, db_session):
        """Database session can execute queries"""
        from sqlalchemy import text

        result = await db_session.execute(text("SELECT 1"))
        value = result.scalar()
        assert value == 1

    async def test_database_rollback_works(self, db_session):
        """Database rollback works (transaction isolation)"""
        from sqlalchemy import text

        # Execute a query
        await db_session.execute(text("SELECT 1"))

        # Rollback should not raise error
        await db_session.rollback()

        # Session should still work
        result = await db_session.execute(text("SELECT 2"))
        value = result.scalar()
        assert value == 2


class TestConsumerDatabaseOperations:
    """Tests for consumer database operations"""

    async def test_create_consumer_in_db(self, db_session, sample_consumer):
        """Can create consumer in database"""
        consumer = Consumer()
        consumer.id = sample_consumer["id"]
        consumer.consumer_number = sample_consumer["consumer_number"]
        consumer.name = "Test Consumer"
        consumer.username = sample_consumer["username"]
        consumer.password = "test_password"
        consumer.is_active = True
        consumer.created_at = sample_consumer["created_at"]

        db_session.add(consumer)
        await db_session.flush()

        # Verify consumer exists
        from sqlalchemy import select

        query = select(Consumer).where(Consumer.id == consumer.id)
        result = await db_session.execute(query)
        found_consumer = result.scalar_one_or_none()

        assert found_consumer is not None
        assert found_consumer.consumer_number == sample_consumer["consumer_number"]

    async def test_query_consumer_by_number(self, db_session, sample_consumer):
        """Can query consumer by consumer number"""
        # Create consumer
        consumer = Consumer()
        consumer.id = sample_consumer["id"]
        consumer.consumer_number = sample_consumer["consumer_number"]
        consumer.name = "Test Consumer"
        consumer.username = sample_consumer["username"]
        consumer.password = "test_password"
        consumer.is_active = True

        db_session.add(consumer)
        await db_session.flush()

        # Query by number
        from sqlalchemy import select

        query = select(Consumer).where(
            Consumer.consumer_number == sample_consumer["consumer_number"]
        )
        result = await db_session.execute(query)
        found_consumer = result.scalar_one_or_none()

        assert found_consumer is not None
        assert found_consumer.consumer_number == sample_consumer["consumer_number"]
