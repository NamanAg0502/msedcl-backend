"""Consumer service with database operations"""

from uuid import UUID
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from src.core.logging import get_logger
from src.models.consumer import Consumer
from src.schemas.consumer import ConsumerCreate, ConsumerUpdate
from src.utils.exceptions import (
    ConsumerNotFoundError,
    DuplicateConsumerError,
    DatabaseError,
)

logger = get_logger(__name__)


class ConsumerService:
    """Service layer for consumer operations"""

    def __init__(self, db: AsyncSession):
        """Initialize consumer service

        Args:
            db: Async database session
        """
        self.db = db

    async def create_consumer(self, consumer_data: ConsumerCreate) -> Consumer:
        """Create new consumer

        Args:
            consumer_data: Consumer creation schema

        Returns:
            Created consumer model

        Raises:
            DuplicateConsumerError: If consumer_number already exists
            DatabaseError: If database operation fails
        """
        try:
            consumer = Consumer(
                consumer_number=consumer_data.consumer_number,
                name=consumer_data.name,
                service_address=consumer_data.service_address,
                phone=consumer_data.phone,
                email=consumer_data.email,
                username=consumer_data.username,
                password=consumer_data.password,  # Should be encrypted in production
            )

            self.db.add(consumer)
            await self.db.flush()  # Flush to get the ID
            await self.db.commit()

            logger.info(f"Created consumer: {consumer.consumer_number}")
            return consumer

        except IntegrityError as e:
            await self.db.rollback()
            if "consumer_number" in str(e):
                logger.warning(
                    f"Duplicate consumer_number: {consumer_data.consumer_number}"
                )
                raise DuplicateConsumerError(
                    f"Consumer with number {consumer_data.consumer_number} "
                    "already exists"
                )
            logger.error(f"Integrity error: {str(e)}")
            raise DatabaseError(f"Database constraint violation: {str(e)}")

        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to create consumer: {str(e)}")
            raise DatabaseError(f"Failed to create consumer: {str(e)}")

    async def get_consumer_by_id(self, consumer_id: UUID) -> Consumer:
        """Get consumer by ID

        Args:
            consumer_id: Consumer UUID

        Returns:
            Consumer model

        Raises:
            ConsumerNotFoundError: If consumer not found
        """
        try:
            query = select(Consumer).where(Consumer.id == consumer_id)
            result = await self.db.execute(query)
            consumer = result.scalar_one_or_none()

            if not consumer:
                logger.warning(f"Consumer not found: {consumer_id}")
                raise ConsumerNotFoundError(f"Consumer {consumer_id} not found")

            return consumer

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get consumer: {str(e)}")
            raise DatabaseError(f"Failed to get consumer: {str(e)}")

    async def get_consumer_by_number(self, consumer_number: str) -> Consumer:
        """Get consumer by consumer_number

        Args:
            consumer_number: MSEDCL consumer number

        Returns:
            Consumer model

        Raises:
            ConsumerNotFoundError: If consumer not found
        """
        try:
            query = select(Consumer).where(Consumer.consumer_number == consumer_number)
            result = await self.db.execute(query)
            consumer = result.scalar_one_or_none()

            if not consumer:
                logger.warning(f"Consumer not found: {consumer_number}")
                raise ConsumerNotFoundError(f"Consumer {consumer_number} not found")

            return consumer

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get consumer by number: {str(e)}")
            raise DatabaseError(f"Failed to get consumer by number: {str(e)}")

    async def get_consumer_by_user_id(self, user_id: UUID) -> Consumer:
        """Get consumer by user_id

        Args:
            user_id: User UUID from auth system

        Returns:
            Consumer model

        Raises:
            ConsumerNotFoundError: If consumer not found
        """
        try:
            # Query using raw SQL since Consumer ORM model doesn't have user_id
            # but the table schema does
            from sqlalchemy import text

            query = text(
                """
                SELECT id, msedcl_consumer_id, login_name, password_encrypted,
                       email_assigned, status, last_bill_date, last_sync_at,
                       created_at, updated_at
                FROM consumers
                WHERE user_id = :user_id
                LIMIT 1
                """
            )
            result = await self.db.execute(query, {"user_id": str(user_id)})
            row = result.fetchone()

            if not row:
                logger.warning(f"Consumer not found for user: {user_id}")
                raise ConsumerNotFoundError(f"Consumer not found for user {user_id}")

            # Convert row to Consumer model
            # Create a minimal Consumer object with available fields
            consumer = Consumer(
                id=row.id,
                consumer_number=row.msedcl_consumer_id,
                name="",  # Not available in current schema
                service_address=None,
                phone=None,
                email=row.email_assigned,
                username=row.login_name,
                password=row.password_encrypted,
                is_active=row.status != "failed" if row.status else True,
                last_bill_date=row.last_bill_date,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )

            # Store additional fields as attributes for access
            consumer.status = row.status
            consumer.last_sync_at = row.last_sync_at

            return consumer

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get consumer by user_id: {str(e)}")
            raise DatabaseError(f"Failed to get consumer by user_id: {str(e)}")

    async def list_consumers(
        self,
        skip: int = 0,
        limit: int = 20,
        active_only: bool = False,
    ) -> tuple[list[Consumer], int]:
        """List consumers with pagination

        Args:
            skip: Number of records to skip
            limit: Maximum records to return
            active_only: Only return active consumers

        Returns:
            Tuple of (consumers list, total count)

        Raises:
            DatabaseError: If query fails
        """
        try:
            # Build query
            query = select(Consumer)
            if active_only:
                query = query.where(Consumer.is_active == True)

            # Get total count
            count_result = await self.db.execute(
                select(Consumer).where(
                    and_(
                        Consumer.is_active == True,
                    )
                    if active_only
                    else and_()
                )
            )
            total = len(count_result.all())

            # Get paginated results
            result = await self.db.execute(query.offset(skip).limit(limit))
            consumers = result.scalars().all()

            logger.debug(
                f"Listed {len(consumers)} consumers (skip={skip}, limit={limit})"
            )
            return consumers, total

        except Exception as e:
            logger.error(f"Failed to list consumers: {str(e)}")
            raise DatabaseError(f"Failed to list consumers: {str(e)}")

    async def update_consumer(
        self,
        consumer_id: UUID,
        consumer_data: ConsumerUpdate,
    ) -> Consumer:
        """Update consumer

        Args:
            consumer_id: Consumer UUID
            consumer_data: Update schema

        Returns:
            Updated consumer model

        Raises:
            ConsumerNotFoundError: If consumer not found
            DatabaseError: If database operation fails
        """
        try:
            consumer = await self.get_consumer_by_id(consumer_id)

            # Update fields if provided
            update_data = consumer_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(consumer, field, value)

            await self.db.flush()
            await self.db.commit()

            logger.info(f"Updated consumer: {consumer_id}")
            return consumer

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to update consumer: {str(e)}")
            raise DatabaseError(f"Failed to update consumer: {str(e)}")

    async def delete_consumer(self, consumer_id: UUID) -> bool:
        """Delete consumer

        Args:
            consumer_id: Consumer UUID

        Returns:
            True if deleted

        Raises:
            ConsumerNotFoundError: If consumer not found
            DatabaseError: If database operation fails
        """
        try:
            consumer = await self.get_consumer_by_id(consumer_id)
            await self.db.delete(consumer)
            await self.db.commit()

            logger.info(f"Deleted consumer: {consumer_id}")
            return True

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to delete consumer: {str(e)}")
            raise DatabaseError(f"Failed to delete consumer: {str(e)}")

    async def increment_login_failure(self, consumer_id: UUID) -> int:
        """Increment login failure count

        Args:
            consumer_id: Consumer UUID

        Returns:
            New failure count

        Raises:
            ConsumerNotFoundError: If consumer not found
            DatabaseError: If database operation fails
        """
        try:
            consumer = await self.get_consumer_by_id(consumer_id)
            consumer.login_failure_count += 1
            await self.db.flush()
            await self.db.commit()

            logger.debug(
                f"Incremented login failure for {consumer_id}: "
                f"{consumer.login_failure_count}"
            )
            return consumer.login_failure_count

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to increment login failure: {str(e)}")
            raise DatabaseError(f"Failed to increment login failure: {str(e)}")

    async def reset_login_failure(self, consumer_id: UUID) -> None:
        """Reset login failure count

        Args:
            consumer_id: Consumer UUID

        Raises:
            ConsumerNotFoundError: If consumer not found
            DatabaseError: If database operation fails
        """
        try:
            consumer = await self.get_consumer_by_id(consumer_id)
            consumer.login_failure_count = 0
            await self.db.flush()
            await self.db.commit()

            logger.debug(f"Reset login failure for {consumer_id}")

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to reset login failure: {str(e)}")
            raise DatabaseError(f"Failed to reset login failure: {str(e)}")
