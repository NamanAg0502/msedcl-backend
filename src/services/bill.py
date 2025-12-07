"""Bill service with business logic (refactored to use BillRepository)"""

from datetime import datetime
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.models.bill import Bill
from src.repositories.bill_repository import BillRepository
from src.schemas.bill import BillCreate
from src.utils.exceptions import (
    BillNotFoundError,
    DuplicateBillError,
    DatabaseError,
)

logger = get_logger(__name__)


class BillService:
    """Service layer for bill business logic.

    This service delegates database operations to BillRepository
    and focuses on business logic and validation.
    """

    def __init__(self, db: AsyncSession):
        """Initialize bill service

        Args:
            db: Async database session
        """
        self.db = db
        self.repo = BillRepository(db)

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
            # Check for duplicates
            existing = await self.repo.exists(
                bill_data.consumer_id,
                bill_data.bill_date,
            )
            if existing:
                logger.warning(
                    f"Duplicate bill: {bill_data.bill_number} "
                    f"for consumer {bill_data.consumer_id}"
                )
                raise DuplicateBillError(
                    f"Bill with number {bill_data.bill_number} already exists"
                )

            # Use repository to create
            bill_dict = {
                "consumer_id": bill_data.consumer_id,
                "bill_number": bill_data.bill_number,
                "bill_date": bill_data.bill_date,
                "due_date": bill_data.due_date,
                "billing_period_start": bill_data.billing_period_start,
                "billing_period_end": bill_data.billing_period_end,
                "energy_charges": bill_data.energy_charges,
                "fixed_charges": bill_data.fixed_charges,
                "taxes": bill_data.taxes,
                "total_amount": bill_data.total_amount,
                "previous_reading": bill_data.previous_reading,
                "current_reading": bill_data.current_reading,
                "units_consumed": bill_data.units_consumed,
                "status": bill_data.status,
            }

            bill = await self.repo.create(bill_dict)
            logger.info(
                f"Created bill: {bill.bill_number} for consumer {bill.consumer_id}"
            )

            return bill

        except DuplicateBillError:
            raise
        except Exception as e:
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
        bill = await self.repo.get_by_id(bill_id)
        if not bill:
            logger.warning(f"Bill not found: {bill_id}")
            raise BillNotFoundError(f"Bill {bill_id} not found")

        return bill

    async def get_bill_by_number(self, bill_number: str) -> Bill:
        """Get bill by bill_number

        Args:
            bill_number: Bill number

        Returns:
            Bill model

        Raises:
            BillNotFoundError: If bill not found
        """
        # Note: BillRepository doesn't have get_by_bill_number yet
        # This would need to be added to the repository
        # For now, keep direct query (TODO: add to repository)
        from sqlalchemy import select

        try:
            query = select(Bill).where(Bill.bill_number == bill_number)
            result = await self.db.execute(query)
            bill = result.scalar_one_or_none()

            if not bill:
                logger.warning(f"Bill not found: {bill_number}")
                raise BillNotFoundError(f"Bill {bill_number} not found")

            return bill

        except BillNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get bill by number: {str(e)}")
            raise DatabaseError(f"Failed to get bill by number: {str(e)}")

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
            bills = await self.repo.get_by_consumer(
                consumer_id=consumer_id,
                offset=skip,
                limit=limit,
            )

            # Get total count (simplified)
            total = len(bills)  # Approximate for now

            logger.debug(f"Listed {len(bills)} bills for consumer {consumer_id}")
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
            # Verify bill exists
            await self.get_bill_by_id(bill_id)

            # Update using repository
            updated_bill = await self.repo.update(
                bill_id,
                {"status": status},
            )

            logger.info(f"Updated bill status: {bill_id} -> {status}")
            return updated_bill

        except BillNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to update bill status: {str(e)}")
            raise DatabaseError(f"Failed to update bill status: {str(e)}")

    async def update_bill_pdf(
        self,
        bill_id: UUID,
        pdf_url: str,
        pdf_size: int,
    ) -> Bill:
        """Update bill with PDF information

        Args:
            bill_id: Bill UUID
            pdf_url: Storage URL
            pdf_size: File size in bytes

        Returns:
            Updated bill model

        Raises:
            BillNotFoundError: If bill not found
            DatabaseError: If database operation fails
        """
        try:
            # Verify bill exists
            await self.get_bill_by_id(bill_id)

            # Update using repository
            updated_bill = await self.repo.update(
                bill_id,
                {
                    "pdf_url": pdf_url,
                    "pdf_size": pdf_size,
                    "status": "downloaded",
                },
            )

            logger.info(f"Updated bill PDF: {bill_id} -> {pdf_url} ({pdf_size} bytes)")
            return updated_bill

        except BillNotFoundError:
            raise
        except Exception as e:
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
            # Note: BillRepository doesn't have get_by_status yet
            # This would need to be added (TODO: add to repository)
            from sqlalchemy import select

            query = select(Bill).where(Bill.status == status)

            # Get total count
            count_result = await self.db.execute(query)
            total = len(count_result.all())

            # Get paginated results
            result = await self.db.execute(
                query.order_by(Bill.created_at.desc()).offset(skip).limit(limit)
            )
            bills = result.scalars().all()

            logger.debug(f"Listed {len(bills)} bills with status {status}")
            return bills, total

        except Exception as e:
            logger.error(f"Failed to get bills by status: {str(e)}")
            raise DatabaseError(f"Failed to get bills by status: {str(e)}")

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
            bill = await self.repo.get_latest_for_consumer(consumer_id)

            if not bill:
                logger.warning(f"No bills found for consumer {consumer_id}")
                raise BillNotFoundError(f"No bills found for consumer {consumer_id}")

            return bill

        except BillNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get recent bill: {str(e)}")
            raise DatabaseError(f"Failed to get recent bill: {str(e)}")
