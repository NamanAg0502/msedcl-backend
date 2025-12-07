"""Consumer service with business logic (refactored to use ConsumerRepository)"""

from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.models.consumer import Consumer
from src.repositories.consumer_repository import ConsumerRepository
from src.schemas.consumer import ConsumerCreate, ConsumerUpdate
from src.utils.exceptions import (
    ConsumerNotFoundError,
    DuplicateConsumerError,
    DatabaseError,
)

logger = get_logger(__name__)


class ConsumerService:
    """Service layer for consumer business logic.

    This service delegates database operations to ConsumerRepository
    and focuses on business logic and validation.
    """

    def __init__(self, db: AsyncSession):
        """Initialize consumer service

        Args:
            db: Async database session
        """
        self.db = db
        self.repo = ConsumerRepository(db)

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
            # Check for duplicates
            existing = await self.repo.get_by_consumer_number(
                consumer_data.consumer_number
            )
            if existing:
                logger.warning(
                    f"Duplicate consumer_number: {consumer_data.consumer_number}"
                )
                raise DuplicateConsumerError(
                    f"Consumer with number {consumer_data.consumer_number} "
                    "already exists"
                )

            # Use repository to create
            consumer_dict = {
                "msedcl_consumer_id": consumer_data.consumer_number,
                "login_name": consumer_data.username,
                "password_encrypted": consumer_data.password,  # Should be encrypted
                "email_assigned": consumer_data.email,
            }

            consumer = await self.repo.create(consumer_dict)
            logger.info(f"Created consumer: {consumer.msedcl_consumer_id}")

            return consumer

        except DuplicateConsumerError:
            raise
        except Exception as e:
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
        consumer = await self.repo.get_by_id(consumer_id)
        if not consumer:
            logger.warning(f"Consumer not found: {consumer_id}")
            raise ConsumerNotFoundError(f"Consumer {consumer_id} not found")

        return consumer

    async def get_consumer_by_number(self, consumer_number: str) -> Consumer:
        """Get consumer by consumer_number

        Args:
            consumer_number: MSEDCL consumer number

        Returns:
            Consumer model

        Raises:
            ConsumerNotFoundError: If consumer not found
        """
        consumer = await self.repo.get_by_consumer_number(consumer_number)
        if not consumer:
            logger.warning(f"Consumer not found: {consumer_number}")
            raise ConsumerNotFoundError(f"Consumer {consumer_number} not found")

        return consumer

    async def get_consumer_by_user_id(self, user_id: UUID) -> Consumer:
        """Get consumer by user_id

        Args:
            user_id: User UUID from auth system

        Returns:
            Consumer model

        Raises:
            ConsumerNotFoundError: If consumer not found
        """
        # This functionality requires a repository method
        # For now, fall back to direct query (TODO: add to repository)
        from sqlalchemy import text

        try:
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
            consumer = Consumer(
                id=row.id,
                consumer_number=row.msedcl_consumer_id,
                name="",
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
            consumers = await self.repo.list_all(
                offset=skip,
                limit=limit,
                active_only=active_only,
            )

            # Get total count (simplified - could add count method to repo)
            total = len(consumers)  # Approximate for now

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
            # Verify consumer exists
            consumer = await self.get_consumer_by_id(consumer_id)

            # Update using repository
            update_data = consumer_data.model_dump(exclude_unset=True)
            updated_consumer = await self.repo.update(consumer_id, update_data)

            logger.info(f"Updated consumer: {consumer_id}")
            return updated_consumer

        except ConsumerNotFoundError:
            raise
        except Exception as e:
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
            # Verify consumer exists
            await self.get_consumer_by_id(consumer_id)

            # Delete using repository
            await self.repo.delete(consumer_id)

            logger.info(f"Deleted consumer: {consumer_id}")
            return True

        except ConsumerNotFoundError:
            raise
        except Exception as e:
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
            new_count = (consumer.login_failure_count or 0) + 1

            await self.repo.update(
                consumer_id,
                {"login_failure_count": new_count},
            )

            logger.debug(
                f"Incremented login failure for {consumer_id}: {new_count}"
            )
            return new_count

        except ConsumerNotFoundError:
            raise
        except Exception as e:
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
            # Verify consumer exists
            await self.get_consumer_by_id(consumer_id)

            await self.repo.update(
                consumer_id,
                {"login_failure_count": 0},
            )

            logger.debug(f"Reset login failure for {consumer_id}")

        except ConsumerNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to reset login failure: {str(e)}")
            raise DatabaseError(f"Failed to reset login failure: {str(e)}")

    async def get_consumers_due_for_sync(
        self,
        days_threshold: int = 37,
    ) -> list[UUID]:
        """Get consumer IDs due for sync (business logic method)

        Args:
            days_threshold: Number of days since last bill before sync is due

        Returns:
            List of consumer UUIDs due for sync

        Raises:
            DatabaseError: If query fails
        """
        try:
            consumer_ids = await self.repo.get_consumers_due_for_sync(
                days_threshold=days_threshold
            )

            logger.info(
                f"Found {len(consumer_ids)} consumers due for sync "
                f"(threshold: {days_threshold} days)"
            )
            return consumer_ids

        except Exception as e:
            logger.error(f"Failed to get consumers due for sync: {str(e)}")
            raise DatabaseError(f"Failed to get consumers due for sync: {str(e)}")
