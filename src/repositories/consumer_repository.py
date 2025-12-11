"""Consumer repository for database operations.

This module handles all consumer-related database operations.
"""

from datetime import date, datetime, timedelta
from typing import List, Optional
from uuid import UUID

import structlog
from sqlalchemy import and_, or_, select, update, text, cast
from sqlalchemy.dialects.postgresql import ENUM as PG_ENUM
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.consumer import Consumer
from src.models.enums import ConsumerStatus


class ConsumerRepository:
    """Repository for consumer database operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository with database session.

        Args:
            db: Async SQLAlchemy session
        """
        self.db = db
        self.log = structlog.get_logger(__name__)

    async def get_by_id(self, consumer_id: UUID) -> Optional[Consumer]:
        """Get consumer by ID.

        Args:
            consumer_id: Consumer UUID

        Returns:
            Consumer model or None if not found
        """
        try:
            stmt = select(Consumer).where(Consumer.id == consumer_id)
            result = await self.db.execute(stmt)
            consumer = result.scalar_one_or_none()

            if consumer:
                self.log.debug("Consumer found", consumer_id=str(consumer_id))
            else:
                self.log.debug("Consumer not found", consumer_id=str(consumer_id))

            return consumer

        except Exception as e:
            self.log.error(
                "Failed to get consumer by ID",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_by_consumer_number(
        self, consumer_number: str
    ) -> Optional[Consumer]:
        """Get consumer by MSEDCL consumer number.

        Args:
            consumer_number: MSEDCL consumer ID (12 digits)

        Returns:
            Consumer model or None if not found
        """
        try:
            stmt = select(Consumer).where(
                Consumer.msedcl_consumer_id == consumer_number
            )
            result = await self.db.execute(stmt)
            consumer = result.scalar_one_or_none()

            if consumer:
                self.log.debug(
                    "Consumer found by number", consumer_number=consumer_number
                )
            else:
                self.log.debug(
                    "Consumer not found by number", consumer_number=consumer_number
                )

            return consumer

        except Exception as e:
            self.log.error(
                "Failed to get consumer by number",
                consumer_number=consumer_number,
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_by_login_name(self, login_name: str) -> Optional[Consumer]:
        """Get consumer by login name.

        Args:
            login_name: Portal login name

        Returns:
            Consumer model or None if not found
        """
        try:
            stmt = select(Consumer).where(Consumer.login_name == login_name)
            result = await self.db.execute(stmt)
            consumer = result.scalar_one_or_none()

            if consumer:
                self.log.debug("Consumer found by login name", login_name=login_name)
            else:
                self.log.debug(
                    "Consumer not found by login name", login_name=login_name
                )

            return consumer

        except Exception as e:
            self.log.error(
                "Failed to get consumer by login name",
                login_name=login_name,
                error=str(e),
                exc_info=True,
            )
            raise

    async def create(self, consumer_data: dict) -> Consumer:
        """Create new consumer.

        Args:
            consumer_data: Dictionary with consumer fields

        Returns:
            Created Consumer model

        Raises:
            Exception: If creation fails
        """
        try:
            # If status is provided as a string, ensure it's lowercase
            # The database column is ENUM type, so we need to cast it
            if "status" in consumer_data:
                if isinstance(consumer_data["status"], str):
                    consumer_data["status"] = consumer_data["status"].lower()
                elif hasattr(consumer_data["status"], "value"):
                    # Convert enum instance to lowercase string value
                    consumer_data["status"] = consumer_data["status"].value.lower()
            
            consumer = Consumer(**consumer_data)
            self.db.add(consumer)
            
            # Before commit, ensure status is cast to enum type if it's a string
            # SQLAlchemy ORM should handle this, but if not, we'll need to use raw SQL
            await self.db.commit()
            await self.db.refresh(consumer)

            self.log.info(
                "Consumer created",
                consumer_id=str(consumer.id),
                msedcl_consumer_id=consumer.msedcl_consumer_id,
            )

            return consumer

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to create consumer",
                consumer_data=consumer_data,
                error=str(e),
                exc_info=True,
            )
            raise

    async def update(self, consumer_id: UUID, updates: dict) -> Consumer:
        """Update consumer fields.

        Args:
            consumer_id: Consumer UUID
            updates: Dictionary of fields to update

        Returns:
            Updated Consumer model

        Raises:
            Exception: If update fails or consumer not found
        """
        try:
            # Add updated_at timestamp
            updates["updated_at"] = datetime.utcnow()

            stmt = (
                update(Consumer)
                .where(Consumer.id == consumer_id)
                .values(**updates)
                .returning(Consumer)
            )

            result = await self.db.execute(stmt)
            await self.db.commit()

            consumer = result.scalar_one()

            self.log.info(
                "Consumer updated",
                consumer_id=str(consumer_id),
                fields=list(updates.keys()),
            )

            return consumer

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to update consumer",
                consumer_id=str(consumer_id),
                updates=updates,
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_consumers_due_for_sync(
        self, days_threshold: int = 37
    ) -> List[UUID]:
        """Get consumer IDs due for bill sync.

        A consumer is due for sync if:
        - Status is ACTIVE
        - last_bill_date is None OR
        - last_bill_date + days_threshold <= today

        Args:
            days_threshold: Number of days between syncs (default 37 for monthly + buffer)

        Returns:
            List of consumer UUIDs due for sync
        """
        try:
            cutoff_date = date.today() - timedelta(days=days_threshold)

            stmt = (
                select(Consumer.id)
                .where(Consumer.status == ConsumerStatus.ACTIVE)
                .where(
                    or_(
                        Consumer.last_bill_date.is_(None),
                        Consumer.last_bill_date <= cutoff_date,
                    )
                )
            )

            result = await self.db.execute(stmt)
            consumer_ids = [row[0] for row in result.fetchall()]

            self.log.info(
                "Found consumers due for sync",
                count=len(consumer_ids),
                cutoff_date=str(cutoff_date),
            )

            return consumer_ids

        except Exception as e:
            self.log.error(
                "Failed to get consumers due for sync",
                days_threshold=days_threshold,
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_all(
        self,
        status: Optional[ConsumerStatus] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Consumer]:
        """Get all consumers with optional filtering.

        Args:
            status: Filter by status (optional)
            limit: Maximum number of results
            offset: Number of results to skip

        Returns:
            List of Consumer models
        """
        try:
            stmt = select(Consumer).order_by(Consumer.created_at.desc())

            if status:
                stmt = stmt.where(Consumer.status == status)

            stmt = stmt.limit(limit).offset(offset)

            result = await self.db.execute(stmt)
            consumers = result.scalars().all()

            self.log.debug(
                "Retrieved consumers",
                count=len(consumers),
                status=status.value if status else "all",
                limit=limit,
                offset=offset,
            )

            return list(consumers)

        except Exception as e:
            self.log.error(
                "Failed to get all consumers",
                status=status,
                limit=limit,
                offset=offset,
                error=str(e),
                exc_info=True,
            )
            raise
