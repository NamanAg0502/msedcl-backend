"""Bill service with database operations"""

from datetime import datetime
from uuid import UUID
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from src.core.logging import get_logger
from src.models.bill import Bill
from src.schemas.bill import BillCreate
from src.utils.exceptions import (
    BillNotFoundError,
    DuplicateBillError,
    DatabaseError,
)

logger = get_logger(__name__)


class BillService:
    """Service layer for bill operations"""

    def __init__(self, db: AsyncSession):
        """Initialize bill service

        Args:
            db: Async database session
        """
        self.db = db

    async def create_bill(self, bill_data: BillCreate) -> Bill:
        """Create new bill

        Args:
            bill_data: Bill creation schema

        Returns:
            Created bill model

        Raises:
            DuplicateBillError: If bill_number already exists
            DatabaseError: If database operation fails
        """
        try:
            bill = Bill(
                consumer_id=bill_data.consumer_id,
                bill_number=bill_data.bill_number,
                bill_date=bill_data.bill_date,
                due_date=bill_data.due_date,
                billing_period_start=bill_data.billing_period_start,
                billing_period_end=bill_data.billing_period_end,
                energy_charges=bill_data.energy_charges,
                fixed_charges=bill_data.fixed_charges,
                taxes=bill_data.taxes,
                total_amount=bill_data.total_amount,
                previous_reading=bill_data.previous_reading,
                current_reading=bill_data.current_reading,
                units_consumed=bill_data.units_consumed,
                status=bill_data.status,
            )

            self.db.add(bill)
            await self.db.flush()
            await self.db.commit()

            logger.info(
                f"Created bill: {bill.bill_number} "
                f"for consumer {bill.consumer_id}"
            )
            return bill

        except IntegrityError as e:
            await self.db.rollback()
            if "bill_number" in str(e):
                logger.warning(
                    f"Duplicate bill_number: {bill_data.bill_number}"
                )
                raise DuplicateBillError(
                    f"Bill with number {bill_data.bill_number} "
                    "already exists"
                )
            logger.error(f"Integrity error: {str(e)}")
            raise DatabaseError(f"Database constraint violation: {str(e)}")

        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to create bill: {str(e)}")
            raise DatabaseError(f"Failed to create bill: {str(e)}")

    async def get_bill_by_id(self, bill_id: UUID) -> Bill:
        """Get bill by ID

        Args:
            bill_id: Bill UUID

        Returns:
            Bill model

        Raises:
            BillNotFoundError: If bill not found
        """
        try:
            query = select(Bill).where(Bill.id == bill_id)
            result = await self.db.execute(query)
            bill = result.scalar_one_or_none()

            if not bill:
                logger.warning(f"Bill not found: {bill_id}")
                raise BillNotFoundError(f"Bill {bill_id} not found")

            return bill

        except BillNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get bill: {str(e)}")
            raise DatabaseError(f"Failed to get bill: {str(e)}")

    async def get_bill_by_number(self, bill_number: str) -> Bill:
        """Get bill by bill_number

        Args:
            bill_number: Bill number

        Returns:
            Bill model

        Raises:
            BillNotFoundError: If bill not found
        """
        try:
            query = select(Bill).where(Bill.bill_number == bill_number)
            result = await self.db.execute(query)
            bill = result.scalar_one_or_none()

            if not bill:
                logger.warning(f"Bill not found: {bill_number}")
                raise BillNotFoundError(
                    f"Bill {bill_number} not found"
                )

            return bill

        except BillNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get bill by number: {str(e)}")
            raise DatabaseError(
                f"Failed to get bill by number: {str(e)}"
            )

    async def list_bills_by_consumer(
        self,
        consumer_id: UUID,
        skip: int = 0,
        limit: int = 20,
        status: str = None,
    ) -> tuple[list[Bill], int]:
        """List bills for consumer with pagination

        Args:
            consumer_id: Consumer UUID
            skip: Number of records to skip
            limit: Maximum records to return
            status: Filter by status (optional)

        Returns:
            Tuple of (bills list, total count)

        Raises:
            DatabaseError: If query fails
        """
        try:
            # Build query
            query = select(Bill).where(Bill.consumer_id == consumer_id)
            if status:
                query = query.where(Bill.status == status)

            # Get total count
            count_query = select(Bill).where(
                and_(
                    Bill.consumer_id == consumer_id,
                    Bill.status == status,
                )
                if status
                else Bill.consumer_id == consumer_id
            )
            count_result = await self.db.execute(count_query)
            total = len(count_result.all())

            # Get paginated results
            result = await self.db.execute(
                query.order_by(Bill.bill_date.desc())
                .offset(skip)
                .limit(limit)
            )
            bills = result.scalars().all()

            logger.debug(
                f"Listed {len(bills)} bills for consumer {consumer_id}"
            )
            return bills, total

        except Exception as e:
            logger.error(f"Failed to list bills: {str(e)}")
            raise DatabaseError(f"Failed to list bills: {str(e)}")

    async def update_bill_status(
        self,
        bill_id: UUID,
        status: str,
    ) -> Bill:
        """Update bill status

        Args:
            bill_id: Bill UUID
            status: New status

        Returns:
            Updated bill model

        Raises:
            BillNotFoundError: If bill not found
            DatabaseError: If database operation fails
        """
        try:
            bill = await self.get_bill_by_id(bill_id)
            bill.status = status
            await self.db.flush()
            await self.db.commit()

            logger.info(f"Updated bill status: {bill_id} -> {status}")
            return bill

        except BillNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to update bill status: {str(e)}")
            raise DatabaseError(
                f"Failed to update bill status: {str(e)}"
            )

    async def update_bill_pdf(
        self,
        bill_id: UUID,
        pdf_url: str,
        pdf_size: int,
    ) -> Bill:
        """Update bill with PDF information

        Args:
            bill_id: Bill UUID
            pdf_url: S3 public URL
            pdf_size: File size in bytes

        Returns:
            Updated bill model

        Raises:
            BillNotFoundError: If bill not found
            DatabaseError: If database operation fails
        """
        try:
            bill = await self.get_bill_by_id(bill_id)
            bill.pdf_url = pdf_url
            bill.pdf_size = pdf_size
            bill.status = "downloaded"
            await self.db.flush()
            await self.db.commit()

            logger.info(
                f"Updated bill PDF: {bill_id} -> {pdf_url} ({pdf_size} bytes)"
            )
            return bill

        except BillNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to update bill PDF: {str(e)}")
            raise DatabaseError(f"Failed to update bill PDF: {str(e)}")

    async def get_bills_by_status(
        self,
        status: str,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[Bill], int]:
        """Get bills with specific status

        Args:
            status: Bill status to filter
            skip: Number of records to skip
            limit: Maximum records to return

        Returns:
            Tuple of (bills list, total count)

        Raises:
            DatabaseError: If query fails
        """
        try:
            query = select(Bill).where(Bill.status == status)

            # Get total count
            count_result = await self.db.execute(
                select(Bill).where(Bill.status == status)
            )
            total = len(count_result.all())

            # Get paginated results
            result = await self.db.execute(
                query.order_by(Bill.created_at.desc())
                .offset(skip)
                .limit(limit)
            )
            bills = result.scalars().all()

            logger.debug(
                f"Listed {len(bills)} bills with status {status}"
            )
            return bills, total

        except Exception as e:
            logger.error(f"Failed to get bills by status: {str(e)}")
            raise DatabaseError(
                f"Failed to get bills by status: {str(e)}"
            )

    async def get_recent_bill(self, consumer_id: UUID) -> Bill:
        """Get most recent bill for consumer

        Args:
            consumer_id: Consumer UUID

        Returns:
            Most recent bill model

        Raises:
            BillNotFoundError: If no bills found
            DatabaseError: If query fails
        """
        try:
            query = (
                select(Bill)
                .where(Bill.consumer_id == consumer_id)
                .order_by(Bill.bill_date.desc())
                .limit(1)
            )
            result = await self.db.execute(query)
            bill = result.scalar_one_or_none()

            if not bill:
                logger.warning(
                    f"No bills found for consumer {consumer_id}"
                )
                raise BillNotFoundError(
                    f"No bills found for consumer {consumer_id}"
                )

            return bill

        except BillNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get recent bill: {str(e)}")
            raise DatabaseError(f"Failed to get recent bill: {str(e)}")
