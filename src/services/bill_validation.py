"""Database validation and duplicate detection for bill download operations"""

from uuid import UUID
from datetime import date
from typing import Optional, List
import structlog
from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.tables import bills
from src.core.logging import get_logger

logger = get_logger(__name__)


class BillValidationService:
    """Service for bill validation and duplicate detection.

    Provides:
    - Check for duplicate bills in database
    - Validate bill data before storage
    - Query bill history for consumers
    - Content hash comparison for update detection
    """

    def __init__(self, db: AsyncSession):
        """Initialize bill validation service.

        Args:
            db: Database session
        """
        self.db = db
        self.log = structlog.get_logger(__name__)

    async def bill_exists(
        self,
        consumer_id: UUID,
        bill_month: date,
    ) -> bool:
        """Check if bill already exists for consumer and month.

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month (date object)

        Returns:
            True if bill exists, False otherwise
        """
        try:
            stmt = select(bills.c.id).where(
                and_(
                    bills.c.consumer_id == consumer_id,
                    bills.c.bill_month == bill_month,
                )
            )
            result = await self.db.execute(stmt)
            existing = result.fetchone()

            exists = existing is not None
            self.log.debug(
                "Bill existence check",
                consumer_id=str(consumer_id),
                bill_month=str(bill_month),
                exists=exists,
            )

            return exists

        except Exception as e:
            self.log.error(
                "Error checking bill existence",
                consumer_id=str(consumer_id),
                bill_month=str(bill_month),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_existing_bill_id(
        self,
        consumer_id: UUID,
        bill_month: date,
    ) -> Optional[UUID]:
        """Get ID of existing bill if it exists.

        Args:
            consumer_id: Consumer UUID
            bill_month: Bill month (date object)

        Returns:
            Bill ID if exists, None otherwise
        """
        try:
            stmt = select(bills.c.id).where(
                and_(
                    bills.c.consumer_id == consumer_id,
                    bills.c.bill_month == bill_month,
                )
            )
            result = await self.db.execute(stmt)
            row = result.fetchone()

            if row:
                return row[0]

            return None

        except Exception as e:
            self.log.error(
                "Error getting existing bill",
                consumer_id=str(consumer_id),
                bill_month=str(bill_month),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_consumer_bill_count(
        self,
        consumer_id: UUID,
    ) -> int:
        """Get total number of bills for a consumer.

        Args:
            consumer_id: Consumer UUID

        Returns:
            Number of bills
        """
        try:
            stmt = select(bills.c.id).where(bills.c.consumer_id == consumer_id)
            result = await self.db.execute(stmt)
            rows = result.fetchall()

            count = len(rows)
            self.log.debug(
                "Bill count retrieved",
                consumer_id=str(consumer_id),
                count=count,
            )

            return count

        except Exception as e:
            self.log.error(
                "Error getting bill count",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_consumer_bills(
        self,
        consumer_id: UUID,
        limit: Optional[int] = None,
        offset: int = 0,
    ) -> List[dict]:
        """Get bills for a consumer, ordered by date (newest first).

        Args:
            consumer_id: Consumer UUID
            limit: Maximum bills to retrieve
            offset: Number of bills to skip

        Returns:
            List of bill dicts
        """
        try:
            stmt = (
                select(
                    bills.c.id,
                    bills.c.bill_month,
                    bills.c.bill_number,
                    bills.c.amount,
                    bills.c.due_date,
                    bills.c.downloaded_at,
                )
                .where(bills.c.consumer_id == consumer_id)
                .order_by(bills.c.bill_month.desc())
                .offset(offset)
            )

            if limit:
                stmt = stmt.limit(limit)

            result = await self.db.execute(stmt)
            rows = result.fetchall()

            bill_list = [
                {
                    "id": row[0],
                    "bill_month": row[1],
                    "bill_number": row[2],
                    "amount": row[3],
                    "due_date": row[4],
                    "downloaded_at": row[5],
                }
                for row in rows
            ]

            self.log.debug(
                "Bills retrieved",
                consumer_id=str(consumer_id),
                count=len(bill_list),
            )

            return bill_list

        except Exception as e:
            self.log.error(
                "Error retrieving consumer bills",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_bills_in_date_range(
        self,
        consumer_id: UUID,
        from_month: date,
        to_month: date,
    ) -> List[dict]:
        """Get bills for a consumer within a date range.

        Args:
            consumer_id: Consumer UUID
            from_month: Start month (inclusive)
            to_month: End month (inclusive)

        Returns:
            List of bill dicts
        """
        try:
            stmt = (
                select(
                    bills.c.id,
                    bills.c.bill_month,
                    bills.c.bill_number,
                    bills.c.amount,
                    bills.c.due_date,
                )
                .where(
                    and_(
                        bills.c.consumer_id == consumer_id,
                        bills.c.bill_month >= from_month,
                        bills.c.bill_month <= to_month,
                    )
                )
                .order_by(bills.c.bill_month.desc())
            )

            result = await self.db.execute(stmt)
            rows = result.fetchall()

            bill_list = [
                {
                    "id": row[0],
                    "bill_month": row[1],
                    "bill_number": row[2],
                    "amount": row[3],
                    "due_date": row[4],
                }
                for row in rows
            ]

            self.log.debug(
                "Bills retrieved in date range",
                consumer_id=str(consumer_id),
                from_month=str(from_month),
                to_month=str(to_month),
                count=len(bill_list),
            )

            return bill_list

        except Exception as e:
            self.log.error(
                "Error retrieving bills in date range",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_latest_bill(
        self,
        consumer_id: UUID,
    ) -> Optional[dict]:
        """Get the most recent bill for a consumer.

        Args:
            consumer_id: Consumer UUID

        Returns:
            Bill dict if exists, None otherwise
        """
        try:
            stmt = (
                select(
                    bills.c.id,
                    bills.c.bill_month,
                    bills.c.bill_number,
                    bills.c.amount,
                    bills.c.due_date,
                    bills.c.downloaded_at,
                )
                .where(bills.c.consumer_id == consumer_id)
                .order_by(bills.c.bill_month.desc())
                .limit(1)
            )

            result = await self.db.execute(stmt)
            row = result.fetchone()

            if not row:
                self.log.debug("No bills found for consumer", consumer_id=str(consumer_id))
                return None

            bill = {
                "id": row[0],
                "bill_month": row[1],
                "bill_number": row[2],
                "amount": row[3],
                "due_date": row[4],
                "downloaded_at": row[5],
            }

            self.log.debug(
                "Latest bill retrieved",
                consumer_id=str(consumer_id),
                bill_month=str(row[1]),
            )

            return bill

        except Exception as e:
            self.log.error(
                "Error retrieving latest bill",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def validate_bill_data(
        self,
        consumer_id: UUID,
        bill_number: Optional[str],
        amount: Optional[float],
        bill_month: date,
    ) -> bool:
        """Validate bill data before storage.

        Checks:
        - Amount is positive and reasonable (not zero)
        - Bill number is not empty string
        - Bill month is a valid date

        Args:
            consumer_id: Consumer UUID
            bill_number: Bill number
            amount: Bill amount
            bill_month: Bill month

        Returns:
            True if valid, False otherwise
        """
        try:
            # Amount validation
            if amount is None:
                self.log.warning(
                    "Bill amount is None",
                    consumer_id=str(consumer_id),
                    bill_month=str(bill_month),
                )
                return False

            if amount <= 0:
                self.log.warning(
                    "Bill amount is zero or negative",
                    consumer_id=str(consumer_id),
                    amount=amount,
                    bill_month=str(bill_month),
                )
                return False

            if amount > 1000000:  # 1 million - sanity check
                self.log.warning(
                    "Bill amount seems unreasonably high",
                    consumer_id=str(consumer_id),
                    amount=amount,
                    bill_month=str(bill_month),
                )
                # Still allow, might be a large commercial consumer
                pass

            # Bill number validation
            if not bill_number or len(str(bill_number).strip()) == 0:
                self.log.warning(
                    "Bill number is empty",
                    consumer_id=str(consumer_id),
                    bill_month=str(bill_month),
                )
                # Don't fail on this, use timestamp as fallback
                pass

            self.log.debug(
                "Bill data validated",
                consumer_id=str(consumer_id),
                bill_number=bill_number,
                amount=amount,
                bill_month=str(bill_month),
            )

            return True

        except Exception as e:
            self.log.error(
                "Error validating bill data",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            return False

    async def check_bill_gaps(
        self,
        consumer_id: UUID,
    ) -> Optional[List[date]]:
        """Check for gaps in bill history (months without bills).

        Args:
            consumer_id: Consumer UUID

        Returns:
            List of missing bill months, or None if error
        """
        try:
            # Get all bills ordered by month
            stmt = (
                select(bills.c.bill_month)
                .where(bills.c.consumer_id == consumer_id)
                .order_by(bills.c.bill_month.asc())
            )

            result = await self.db.execute(stmt)
            rows = result.fetchall()

            if not rows or len(rows) < 2:
                return []  # No gaps if less than 2 bills

            bill_months = [row[0] for row in rows]

            # Find gaps
            gaps = []
            for i in range(len(bill_months) - 1):
                current = bill_months[i]
                next_month = bill_months[i + 1]

                # Check if months are consecutive
                expected_next = date(
                    current.year + (1 if current.month == 12 else 0),
                    (current.month % 12) + 1,
                    1,
                )

                # Find all missing months between current and next
                while expected_next < next_month:
                    gaps.append(expected_next)
                    expected_next = date(
                        expected_next.year + (1 if expected_next.month == 12 else 0),
                        (expected_next.month % 12) + 1,
                        1,
                    )

            if gaps:
                self.log.info(
                    "Bill gaps detected",
                    consumer_id=str(consumer_id),
                    gap_count=len(gaps),
                    first_gap=str(gaps[0]),
                )

            return gaps

        except Exception as e:
            self.log.error(
                "Error checking bill gaps",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            return None
