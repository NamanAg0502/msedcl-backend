"""Repository for bill parsed data database operations."""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

import structlog
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.parsed_data import BillParsedData


class ParsedDataRepository:
    """Repository for parsed bill data operations."""

    def __init__(self, db: AsyncSession):
        """Initialize repository with database session.

        Args:
            db: Async SQLAlchemy session
        """
        self.db = db
        self.log = structlog.get_logger(__name__)

    async def get_by_id(self, parsed_id: UUID) -> Optional[BillParsedData]:
        """Get parsed data by ID.

        Args:
            parsed_id: Parsed data UUID

        Returns:
            BillParsedData model or None if not found
        """
        try:
            stmt = select(BillParsedData).where(BillParsedData.id == parsed_id)
            result = await self.db.execute(stmt)
            return result.scalar_one_or_none()
        except Exception as e:
            self.log.error(
                "Failed to get parsed data by ID",
                parsed_id=str(parsed_id),
                error=str(e),
            )
            raise

    async def get_by_bill_id(self, bill_id: UUID) -> Optional[BillParsedData]:
        """Get parsed data by bill ID.

        Args:
            bill_id: Bill UUID

        Returns:
            BillParsedData model or None if not found
        """
        try:
            stmt = select(BillParsedData).where(BillParsedData.bill_id == bill_id)
            result = await self.db.execute(stmt)
            return result.scalar_one_or_none()
        except Exception as e:
            self.log.error(
                "Failed to get parsed data by bill ID",
                bill_id=str(bill_id),
                error=str(e),
            )
            raise

    async def exists(self, bill_id: UUID) -> bool:
        """Check if parsed data exists for bill.

        Args:
            bill_id: Bill UUID

        Returns:
            True if parsed data exists
        """
        try:
            stmt = select(BillParsedData.id).where(BillParsedData.bill_id == bill_id)
            result = await self.db.execute(stmt)
            return result.scalar_one_or_none() is not None
        except Exception as e:
            self.log.error(
                "Failed to check parsed data existence",
                bill_id=str(bill_id),
                error=str(e),
            )
            raise

    async def create(self, data: dict) -> BillParsedData:
        """Create new parsed data record.

        Args:
            data: Dictionary with parsed data fields

        Returns:
            Created BillParsedData model
        """
        try:
            parsed_data = BillParsedData(**data)
            self.db.add(parsed_data)
            await self.db.commit()
            await self.db.refresh(parsed_data)

            self.log.info(
                "Parsed data created",
                parsed_id=str(parsed_data.id),
                bill_id=str(parsed_data.bill_id),
                validation_status=parsed_data.validation_status,
            )

            return parsed_data
        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to create parsed data",
                bill_id=str(data.get("bill_id")),
                error=str(e),
            )
            raise

    async def update(self, parsed_id: UUID, updates: dict) -> BillParsedData:
        """Update parsed data fields.

        Args:
            parsed_id: Parsed data UUID
            updates: Dictionary of fields to update

        Returns:
            Updated BillParsedData model
        """
        try:
            parsed_data = await self.get_by_id(parsed_id)
            if not parsed_data:
                raise ValueError(f"Parsed data {parsed_id} not found")

            for key, value in updates.items():
                setattr(parsed_data, key, value)

            parsed_data.updated_at = datetime.utcnow()

            await self.db.commit()
            await self.db.refresh(parsed_data)

            self.log.info(
                "Parsed data updated",
                parsed_id=str(parsed_id),
                fields=list(updates.keys()),
            )

            return parsed_data
        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to update parsed data",
                parsed_id=str(parsed_id),
                error=str(e),
            )
            raise

    async def get_by_consumer_no(
        self, consumer_no: str, limit: int = 100, offset: int = 0
    ) -> List[BillParsedData]:
        """Get all parsed data for a consumer number.

        Args:
            consumer_no: MSEDCL consumer number
            limit: Maximum results
            offset: Results to skip

        Returns:
            List of BillParsedData models
        """
        try:
            stmt = (
                select(BillParsedData)
                .where(BillParsedData.consumer_no == consumer_no)
                .order_by(BillParsedData.bill_date.desc())
                .limit(limit)
                .offset(offset)
            )
            result = await self.db.execute(stmt)
            return list(result.scalars().all())
        except Exception as e:
            self.log.error(
                "Failed to get parsed data by consumer",
                consumer_no=consumer_no,
                error=str(e),
            )
            raise

    async def get_by_validation_status(
        self, status: str, limit: int = 100, offset: int = 0
    ) -> List[BillParsedData]:
        """Get parsed data by validation status.

        Args:
            status: Validation status (valid, warnings, errors)
            limit: Maximum results
            offset: Results to skip

        Returns:
            List of BillParsedData models
        """
        try:
            stmt = (
                select(BillParsedData)
                .where(BillParsedData.validation_status == status)
                .order_by(BillParsedData.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            result = await self.db.execute(stmt)
            return list(result.scalars().all())
        except Exception as e:
            self.log.error(
                "Failed to get parsed data by status",
                status=status,
                error=str(e),
            )
            raise

    async def get_all_for_export(
        self,
        consumer_no: Optional[str] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 10000,
    ) -> List[BillParsedData]:
        """Get parsed data for CSV export with optional filters.

        Args:
            consumer_no: Filter by consumer number
            from_date: Filter by bill date >= from_date
            to_date: Filter by bill date <= to_date
            limit: Maximum results

        Returns:
            List of BillParsedData models
        """
        try:
            conditions = []

            if consumer_no:
                conditions.append(BillParsedData.consumer_no == consumer_no)
            if from_date:
                conditions.append(BillParsedData.bill_date >= from_date)
            if to_date:
                conditions.append(BillParsedData.bill_date <= to_date)

            stmt = select(BillParsedData)

            if conditions:
                stmt = stmt.where(and_(*conditions))

            stmt = (
                stmt.order_by(
                    BillParsedData.consumer_no, BillParsedData.bill_date.desc()
                )
                .limit(limit)
            )

            result = await self.db.execute(stmt)
            return list(result.scalars().all())
        except Exception as e:
            self.log.error(
                "Failed to get parsed data for export",
                consumer_no=consumer_no,
                error=str(e),
            )
            raise

    async def delete(self, parsed_id: UUID) -> bool:
        """Delete parsed data record.

        Args:
            parsed_id: Parsed data UUID

        Returns:
            True if deleted
        """
        try:
            parsed_data = await self.get_by_id(parsed_id)
            if not parsed_data:
                return False

            await self.db.delete(parsed_data)
            await self.db.commit()

            self.log.info("Parsed data deleted", parsed_id=str(parsed_id))
            return True
        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to delete parsed data",
                parsed_id=str(parsed_id),
                error=str(e),
            )
            raise
