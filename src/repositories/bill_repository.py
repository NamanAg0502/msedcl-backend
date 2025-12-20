"""Bill repository for database operations.

This module handles all bill-related database operations.
"""

from datetime import date, datetime
from typing import List, Optional
from uuid import UUID

import structlog
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.bill import Bill


class BillRepository:
    """Repository for bill database operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository with database session.

        Args:
            db: Async SQLAlchemy session
        """
        self.db = db
        self.log = structlog.get_logger(__name__)

    async def get_by_id(self, bill_id: UUID) -> Optional[Bill]:
        """Get bill by ID.

        Args:
            bill_id: Bill UUID

        Returns:
            Bill model or None if not found
        """
        try:
            stmt = select(Bill).where(Bill.id == bill_id)
            result = await self.db.execute(stmt)
            bill = result.scalar_one_or_none()

            if bill:
                self.log.debug("Bill found", bill_id=str(bill_id))
            else:
                self.log.debug("Bill not found", bill_id=str(bill_id))

            return bill

        except Exception as e:
            self.log.error(
                "Failed to get bill by ID",
                bill_id=str(bill_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_by_consumer_and_month(
        self, consumer_id: UUID, bill_date: datetime
    ) -> Optional[Bill]:
        """Get bill by consumer and billing date.

        Args:
            consumer_id: Consumer UUID
            bill_date: Bill date

        Returns:
            Bill model or None if not found
        """
        try:
            stmt = select(Bill).where(
                and_(
                    Bill.consumer_id == consumer_id,
                    Bill.bill_date == bill_date,
                )
            )
            result = await self.db.execute(stmt)
            bill = result.scalar_one_or_none()

            if bill:
                self.log.debug(
                    "Bill found",
                    consumer_id=str(consumer_id),
                    bill_date=str(bill_date),
                )
            else:
                self.log.debug(
                    "Bill not found",
                    consumer_id=str(consumer_id),
                    bill_date=str(bill_date),
                )

            return bill

        except Exception as e:
            self.log.error(
                "Failed to get bill by consumer and month",
                consumer_id=str(consumer_id),
                bill_date=str(bill_date),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_latest_for_consumer(self, consumer_id: UUID) -> Optional[Bill]:
        """Get most recent bill for consumer.

        Args:
            consumer_id: Consumer UUID

        Returns:
            Bill model or None if no bills found
        """
        try:
            stmt = (
                select(Bill)
                .where(Bill.consumer_id == consumer_id)
                .order_by(Bill.bill_date.desc())
                .limit(1)
            )
            result = await self.db.execute(stmt)
            bill = result.scalar_one_or_none()

            if bill:
                self.log.debug(
                    "Latest bill found",
                    consumer_id=str(consumer_id),
                    bill_date=str(bill.bill_date),
                )
            else:
                self.log.debug("No bills found", consumer_id=str(consumer_id))

            return bill

        except Exception as e:
            self.log.error(
                "Failed to get latest bill",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_all_for_consumer(
        self, consumer_id: UUID, limit: int = 100, offset: int = 0
    ) -> List[Bill]:
        """Get all bills for consumer.

        Args:
            consumer_id: Consumer UUID
            limit: Maximum number of results
            offset: Number of results to skip

        Returns:
            List of Bill models ordered by date descending
        """
        try:
            stmt = (
                select(Bill)
                .where(Bill.consumer_id == consumer_id)
                .order_by(Bill.bill_date.desc())
                .limit(limit)
                .offset(offset)
            )
            result = await self.db.execute(stmt)
            bills = result.scalars().all()

            self.log.debug(
                "Retrieved bills for consumer",
                consumer_id=str(consumer_id),
                count=len(bills),
                limit=limit,
                offset=offset,
            )

            return list(bills)

        except Exception as e:
            self.log.error(
                "Failed to get bills for consumer",
                consumer_id=str(consumer_id),
                limit=limit,
                offset=offset,
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_oldest_with_storage(
        self, consumer_id: UUID, skip_count: int = 12
    ) -> List[Bill]:
        """Get oldest bills that have storage paths, skipping the most recent ones.

        Used for rolling window cleanup - returns bills older than the
        most recent `skip_count` bills that still have PDFs in storage.

        Args:
            consumer_id: Consumer UUID
            skip_count: Number of most recent bills to keep (default: 12)

        Returns:
            List of Bill models (oldest first) that should have their PDFs deleted
        """
        try:
            # Get all bills with storage_path, ordered by date descending
            # Skip the first `skip_count` (most recent) and return the rest
            stmt = (
                select(Bill)
                .where(
                    and_(
                        Bill.consumer_id == consumer_id,
                        Bill.storage_path.isnot(None),
                    )
                )
                .order_by(Bill.bill_date.desc())
                .offset(skip_count)
            )
            result = await self.db.execute(stmt)
            bills = result.scalars().all()

            self.log.debug(
                "Retrieved oldest bills for cleanup",
                consumer_id=str(consumer_id),
                skip_count=skip_count,
                bills_to_cleanup=len(bills),
            )

            return list(bills)

        except Exception as e:
            self.log.error(
                "Failed to get oldest bills",
                consumer_id=str(consumer_id),
                skip_count=skip_count,
                error=str(e),
                exc_info=True,
            )
            raise

    async def count_with_storage(self, consumer_id: UUID) -> int:
        """Count bills with storage paths for a consumer.

        Args:
            consumer_id: Consumer UUID

        Returns:
            Number of bills with PDFs in storage
        """
        try:
            from sqlalchemy import func

            stmt = select(func.count(Bill.id)).where(
                and_(
                    Bill.consumer_id == consumer_id,
                    Bill.storage_path.isnot(None),
                )
            )
            result = await self.db.execute(stmt)
            count = result.scalar() or 0

            self.log.debug(
                "Counted bills with storage",
                consumer_id=str(consumer_id),
                count=count,
            )

            return count

        except Exception as e:
            self.log.error(
                "Failed to count bills with storage",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def clear_storage_path(self, bill_id: UUID) -> None:
        """Clear storage path for a bill (after PDF is deleted from storage).

        Args:
            bill_id: Bill UUID
        """
        try:
            bill = await self.get_by_id(bill_id)
            if bill:
                bill.storage_path = None
                bill.storage_url = None
                await self.db.commit()

                self.log.info(
                    "Cleared storage path for bill",
                    bill_id=str(bill_id),
                )

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to clear storage path",
                bill_id=str(bill_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def exists(self, consumer_id: UUID, bill_date: datetime) -> bool:
        """Check if bill exists for consumer and date.

        Args:
            consumer_id: Consumer UUID
            bill_date: Bill date

        Returns:
            True if bill exists, False otherwise
        """
        try:
            stmt = select(Bill.id).where(
                and_(
                    Bill.consumer_id == consumer_id,
                    Bill.bill_date == bill_date,
                )
            )
            result = await self.db.execute(stmt)
            exists = result.scalar_one_or_none() is not None

            self.log.debug(
                "Bill existence check",
                consumer_id=str(consumer_id),
                bill_date=str(bill_date),
                exists=exists,
            )

            return exists

        except Exception as e:
            self.log.error(
                "Failed to check bill existence",
                consumer_id=str(consumer_id),
                bill_date=str(bill_date),
                error=str(e),
                exc_info=True,
            )
            raise

    async def create(self, bill_data: dict) -> Bill:
        """Create new bill.

        Args:
            bill_data: Dictionary with bill fields

        Returns:
            Created Bill model

        Raises:
            Exception: If creation fails
        """
        try:
            bill = Bill(**bill_data)
            self.db.add(bill)
            await self.db.commit()
            await self.db.refresh(bill)

            self.log.info(
                "Bill created",
                bill_id=str(bill.id),
                bill_number=bill.bill_number,
                consumer_id=str(bill.consumer_id),
            )

            return bill

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to create bill",
                bill_data=bill_data,
                error=str(e),
                exc_info=True,
            )
            raise

    async def update(self, bill_id: UUID, updates: dict) -> Bill:
        """Update bill fields.

        Args:
            bill_id: Bill UUID
            updates: Dictionary of fields to update

        Returns:
            Updated Bill model

        Raises:
            Exception: If update fails or bill not found
        """
        try:
            # Get bill first
            bill = await self.get_by_id(bill_id)
            if not bill:
                raise ValueError(f"Bill {bill_id} not found")

            # Update fields
            for key, value in updates.items():
                setattr(bill, key, value)

            bill.updated_at = datetime.utcnow()

            await self.db.commit()
            await self.db.refresh(bill)

            self.log.info(
                "Bill updated",
                bill_id=str(bill_id),
                fields=list(updates.keys()),
            )

            return bill

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to update bill",
                bill_id=str(bill_id),
                updates=updates,
                error=str(e),
                exc_info=True,
            )
            raise
