"""Job/Task service with business logic."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.models.task_log import TaskLog
from src.repositories.job_repository import JobRepository
from src.schemas.task import JobStatus, JobType
from src.utils.exceptions import (
    DatabaseError,
    JobNotFoundError,
)

logger = get_logger(__name__)


class JobService:
    """Service layer for job/task business logic.

    This service delegates database operations to JobRepository
    and focuses on business logic and validation.
    """

    def __init__(self, db: AsyncSession):
        """Initialize job service

        Args:
            db: Async database session
        """
        self.db = db
        self.repo = JobRepository(db)

    async def create_job(
        self,
        task_type: JobType,
        consumer_id: UUID = None,
    ) -> TaskLog:
        """Create new job

        Args:
            task_type: Type of task (JobType enum)
            consumer_id: Optional consumer ID

        Returns:
            Created job model

        Raises:
            DatabaseError: If database operation fails
        """
        try:
            job_data = {
                "consumer_id": consumer_id,
                "task_type": task_type,
                "status": JobStatus.PENDING.value,
                "start_time": datetime.utcnow(),
            }

            job = await self.repo.create_job(job_data)
            logger.info(
                f"Created job: {job['id']} ({task_type}) for consumer {consumer_id}"
            )

            # Convert dict to TaskLog (for compatibility)
            task_log = TaskLog(
                id=job["id"],
                consumer_id=consumer_id,
                task_type=task_type,
                status=JobStatus.PENDING.value,
                start_time=job_data["start_time"],
            )

            return task_log

        except Exception as e:
            logger.error(f"Failed to create job: {str(e)}")
            raise DatabaseError(f"Failed to create job: {str(e)}")

    async def get_job_by_id(self, job_id: UUID) -> TaskLog:
        """Get job by ID

        Args:
            job_id: Job UUID

        Returns:
            Job model

        Raises:
            JobNotFoundError: If job not found
        """
        try:
            job = await self.repo.get_job(job_id)
            if not job:
                logger.warning(f"Job not found: {job_id}")
                raise JobNotFoundError(f"Job {job_id} not found")

            # Convert dict to TaskLog
            task_log = TaskLog(
                id=job["id"],
                consumer_id=job.get("consumer_id"),
                task_type=job.get("type"),
                status=job.get("status"),
                start_time=job.get("created_at"),
                end_time=job.get("completed_at"),
                duration_seconds=job.get("duration_seconds"),
                error_message=job.get("error"),
                error_type=job.get("error_type"),
                retry_count=job.get("attempt", 0),
                result_data=job.get("result"),
            )

            return task_log

        except JobNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get job: {str(e)}")
            raise DatabaseError(f"Failed to get job: {str(e)}")

    async def claim_next_job(
        self,
        task_type: JobType = None,
    ) -> TaskLog:
        """Claim next pending job with FOR UPDATE SKIP LOCKED

        Uses PostgreSQL's FOR UPDATE SKIP LOCKED to atomically
        claim a job without blocking other workers.

        Args:
            task_type: Optional filter by task type

        Returns:
            Claimed job model

        Raises:
            JobNotFoundError: If no pending jobs available
            DatabaseError: If database operation fails
        """
        # Note: This functionality is not in JobRepository yet
        # Would need to be added for full refactoring
        # For now, keep the original implementation
        from sqlalchemy import and_, select

        try:
            # Build where clause
            where_clause = TaskLog.status == JobStatus.PENDING.value
            if task_type:
                where_clause = and_(
                    where_clause,
                    TaskLog.task_type == task_type,
                )

            # Query with FOR UPDATE SKIP LOCKED
            query = (
                select(TaskLog)
                .where(where_clause)
                .order_by(TaskLog.created_at.asc())
                .limit(1)
                .with_for_update(skip_locked=True)
            )

            result = await self.db.execute(query)
            job = result.scalar_one_or_none()

            if not job:
                logger.debug(f"No pending jobs available(task_type={task_type})")
                raise JobNotFoundError(
                    f"No pending jobs available (task_type={task_type})"
                )

            # Update status to RUNNING
            job.status = JobStatus.RUNNING.value
            await self.db.flush()
            await self.db.commit()

            logger.info(f"Claimed job: {job.id} ({job.task_type})")
            return job

        except JobNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to claim next job: {str(e)}")
            raise DatabaseError(f"Failed to claim next job: {str(e)}")

    async def update_job_status(
        self,
        job_id: UUID,
        status: JobStatus,
        error_message: str = None,
        error_type: str = None,
        retry_count: int = None,
        result_data: dict = None,
    ) -> TaskLog:
        """Update job status

        Args:
            job_id: Job UUID
            status: New status
            error_message: Optional error message
            error_type: Optional error type
            retry_count: Optional retry count
            result_data: Optional result data (JSONB)

        Returns:
            Updated job model

        Raises:
            JobNotFoundError: If job not found
            DatabaseError: If database operation fails
        """
        try:
            # Build update dict
            updates = {
                "status": status.value,
                "completed_at": datetime.utcnow(),
            }

            if error_message is not None:
                updates["error"] = error_message
            if error_type is not None:
                updates["error_type"] = error_type
            if retry_count is not None:
                updates["attempt"] = retry_count
            if result_data is not None:
                updates["result"] = result_data

            # Update using repository
            updated_job = await self.repo.update_job(job_id, updates)

            logger.info(f"Updated job status: {job_id} -> {status.value}")

            # Convert dict to TaskLog
            task_log = TaskLog(
                id=updated_job["id"],
                consumer_id=updated_job.get("consumer_id"),
                task_type=updated_job.get("type"),
                status=updated_job.get("status"),
                start_time=updated_job.get("created_at"),
                end_time=updated_job.get("completed_at"),
                error_message=updated_job.get("error"),
                error_type=updated_job.get("error_type"),
                retry_count=updated_job.get("attempt", 0),
                result_data=updated_job.get("result"),
            )

            return task_log

        except JobNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to update job status: {str(e)}")
            raise DatabaseError(f"Failed to update job status: {str(e)}")

    async def fail_job(
        self,
        job_id: UUID,
        error_message: str,
        error_type: str = None,
    ) -> TaskLog:
        """Mark job as failed

        Args:
            job_id: Job UUID
            error_message: Error message
            error_type: Optional error type

        Returns:
            Updated job model

        Raises:
            JobNotFoundError: If job not found
            DatabaseError: If database operation fails
        """
        return await self.update_job_status(
            job_id,
            JobStatus.FAILED,
            error_message=error_message,
            error_type=error_type,
        )

    async def succeed_job(
        self,
        job_id: UUID,
        result_data: dict = None,
    ) -> TaskLog:
        """Mark job as succeeded

        Args:
            job_id: Job UUID
            result_data: Optional result data

        Returns:
            Updated job model

        Raises:
            JobNotFoundError: If job not found
            DatabaseError: If database operation fails
        """
        return await self.update_job_status(
            job_id,
            JobStatus.SUCCESS,
            result_data=result_data,
        )

    async def retry_job(
        self,
        job_id: UUID,
        error_message: str = None,
    ) -> TaskLog:
        """Mark job for retry

        Args:
            job_id: Job UUID
            error_message: Optional error message

        Returns:
            Updated job model

        Raises:
            JobNotFoundError: If job not found
            DatabaseError: If database operation fails
        """
        try:
            job = await self.get_job_by_id(job_id)
            new_retry_count = job.retry_count + 1

            updates = {
                "status": JobStatus.RETRY.value,
                "attempt": new_retry_count,
                "completed_at": datetime.utcnow(),
            }

            if error_message:
                updates["error"] = error_message

            updated_job = await self.repo.update_job(job_id, updates)

            logger.info(f"Marked job for retry: {job_id} (attempt {new_retry_count})")

            # Convert dict to TaskLog
            task_log = TaskLog(
                id=updated_job["id"],
                consumer_id=updated_job.get("consumer_id"),
                task_type=updated_job.get("type"),
                status=updated_job.get("status"),
                retry_count=updated_job.get("attempt", 0),
            )

            return task_log

        except JobNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to retry job: {str(e)}")
            raise DatabaseError(f"Failed to retry job: {str(e)}")

    async def list_jobs(
        self,
        status: JobStatus = None,
        task_type: JobType = None,
        consumer_id: UUID = None,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[TaskLog], int]:
        """List jobs with optional filters

        Args:
            status: Optional status filter
            task_type: Optional task type filter
            consumer_id: Optional consumer ID filter
            skip: Number of records to skip
            limit: Maximum records to return

        Returns:
            Tuple of (jobs list, total count)

        Raises:
            DatabaseError: If query fails
        """
        # Note: This functionality is not in JobRepository yet
        # Would need to be added for full refactoring
        from sqlalchemy import and_, select

        try:
            # Build query
            query = select(TaskLog)
            filters = []

            if status:
                filters.append(TaskLog.status == status.value)
            if task_type:
                filters.append(TaskLog.task_type == task_type)
            if consumer_id:
                filters.append(TaskLog.consumer_id == consumer_id)

            if filters:
                query = query.where(and_(*filters))

            # Get total count
            count_result = await self.db.execute(query)
            total = len(count_result.all())

            # Get paginated results
            result = await self.db.execute(
                query.order_by(TaskLog.created_at.desc()).offset(skip).limit(limit)
            )
            jobs = result.scalars().all()

            logger.debug(
                f"Listed {len(jobs)} jobs "
                f"(status={status}, task_type={task_type}, "
                f"consumer_id={consumer_id})"
            )
            return jobs, total

        except Exception as e:
            logger.error(f"Failed to list jobs: {str(e)}")
            raise DatabaseError(f"Failed to list jobs: {str(e)}")

    async def get_jobs_by_consumer(
        self,
        consumer_id: UUID,
        skip: int = 0,
        limit: int = 20,
    ) -> tuple[list[TaskLog], int]:
        """Get jobs for specific consumer

        Args:
            consumer_id: Consumer UUID
            skip: Number of records to skip
            limit: Maximum records to return

        Returns:
            Tuple of (jobs list, total count)

        Raises:
            DatabaseError: If query fails
        """
        return await self.list_jobs(
            consumer_id=consumer_id,
            skip=skip,
            limit=limit,
        )

    async def get_running_job_for_consumer(
        self,
        consumer_id: UUID,
    ) -> TaskLog:
        """Get currently running job for consumer

        Args:
            consumer_id: Consumer UUID

        Returns:
            Running job model

        Raises:
            JobNotFoundError: If no running job found
            DatabaseError: If query fails
        """
        from sqlalchemy import and_, select

        try:
            query = select(TaskLog).where(
                and_(
                    TaskLog.consumer_id == consumer_id,
                    TaskLog.status == JobStatus.RUNNING.value,
                )
            )
            result = await self.db.execute(query)
            job = result.scalar_one_or_none()

            if not job:
                logger.debug(f"No running job for consumer {consumer_id}")
                raise JobNotFoundError(f"No running job for consumer {consumer_id}")

            return job

        except JobNotFoundError:
            raise
        except Exception as e:
            logger.error(f"Failed to get running job: {str(e)}")
            raise DatabaseError(f"Failed to get running job: {str(e)}")

    # ============================================================================
    # Scheduler methods (delegate to JobRepository)
    # ============================================================================

    async def get_consumers_due_for_sync(self, days_threshold: int = 37) -> list[UUID]:
        """Get consumer IDs due for sync (business logic method)

        Args:
            days_threshold: Number of days after last_bill_date to consider due

        Returns:
            List of consumer UUIDs due for sync

        Raises:
            DatabaseError: If query fails
        """
        # Note: This is now in ConsumerRepository.get_consumers_due_for_sync()
        # But JobRepository also has this method for compatibility
        # Delegate to repository
        try:
            # Import ConsumerRepository to use its method
            from src.repositories.consumer_repository import ConsumerRepository

            consumer_repo = ConsumerRepository(self.db)
            consumer_ids = await consumer_repo.get_consumers_due_for_sync(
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

    async def create_sync_jobs_bulk(self, consumer_ids: list[UUID]) -> int:
        """Bulk create sync jobs

        Args:
            consumer_ids: List of consumer UUIDs to create jobs for

        Returns:
            Number of jobs created

        Raises:
            DatabaseError: If database operation fails
        """
        try:
            created_count = await self.repo.bulk_create_sync_jobs(consumer_ids)

            logger.info(f"Bulk created {created_count} sync jobs")
            return created_count

        except Exception as e:
            logger.error(f"Failed to create sync jobs bulk: {str(e)}")
            raise DatabaseError(f"Failed to create sync jobs bulk: {str(e)}")

    async def delete_old_jobs(self, days_old: int = 30) -> int:
        """Delete completed/failed jobs older than X days

        Args:
            days_old: Number of days to keep jobs

        Returns:
            Number of jobs deleted

        Raises:
            DatabaseError: If database operation fails
        """
        # Note: This would need to be added to JobRepository
        # For now, keep direct implementation (TODO: add to repository)
        from datetime import timedelta

        from sqlalchemy import and_, delete

        from src.models.enums import JobStatus as JobStatusEnum
        from src.models.tables import jobs

        try:
            cutoff_date = datetime.utcnow() - timedelta(days=days_old)

            stmt = delete(jobs).where(
                and_(
                    jobs.c.status.in_(
                        [
                            JobStatusEnum.COMPLETED.value,
                            JobStatusEnum.FAILED.value,
                            JobStatusEnum.FAILED_PERMANENT.value,
                        ]
                    ),
                    jobs.c.created_at < cutoff_date,
                )
            )

            result = await self.db.execute(stmt)
            deleted_count = result.rowcount
            await self.db.commit()

            logger.info(
                f"Deleted {deleted_count} old jobs (older than {days_old} days)"
            )
            return deleted_count

        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to delete old jobs: {str(e)}")
            raise DatabaseError(f"Failed to delete old jobs: {str(e)}")

    async def reset_stale_waiting_jobs(self) -> int:
        """Reset waiting_retry jobs that are too old

        Returns:
            Number of jobs reset

        Raises:
            DatabaseError: If database operation fails
        """
        # Note: This would need to be added to JobRepository
        # For now, keep direct implementation (TODO: add to repository)
        from datetime import timedelta

        from sqlalchemy import and_, update

        from src.models.enums import JobStatus as JobStatusEnum
        from src.models.tables import jobs

        try:
            cutoff_time = datetime.utcnow() - timedelta(hours=24)

            stmt = (
                update(jobs)
                .where(
                    and_(
                        jobs.c.status == JobStatusEnum.WAITING_RETRY.value,
                        jobs.c.updated_at < cutoff_time,
                    )
                )
                .values(
                    status=JobStatusEnum.PENDING.value,
                    attempt=0,
                    retry_after=None,
                )
            )

            result = await self.db.execute(stmt)
            reset_count = result.rowcount
            await self.db.commit()

            if reset_count > 0:
                logger.info(f"Reset {reset_count} stale waiting_retry jobs")

            return reset_count

        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to reset stale waiting jobs: {str(e)}")
            raise DatabaseError(f"Failed to reset stale waiting jobs: {str(e)}")

    async def get_daily_stats(self) -> dict:
        """Get stats for daily report

        Returns:
            Dictionary with stats

        Raises:
            DatabaseError: If query fails
        """
        # Note: This would need to be added to JobRepository
        # For now, keep direct implementation (TODO: add to repository)
        from datetime import timedelta

        from sqlalchemy import and_, func, select

        from src.models.enums import ConsumerStatus
        from src.models.enums import JobStatus as JobStatusEnum
        from src.models.enums import JobType as JobTypeEnum
        from src.models.tables import consumers, jobs

        try:
            today_start = datetime.utcnow().replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            yesterday_start = today_start - timedelta(days=1)
            yesterday_end = today_start
            stuck_cutoff = datetime.utcnow() - timedelta(hours=24)

            # Jobs created today
            created_today_query = select(func.count(jobs.c.id)).where(
                and_(
                    jobs.c.created_at >= today_start,
                    jobs.c.type == JobTypeEnum.SYNC.value,
                )
            )
            result = await self.db.execute(created_today_query)
            jobs_created_today = result.scalar() or 0

            # Jobs completed yesterday
            completed_yesterday_query = select(func.count(jobs.c.id)).where(
                and_(
                    jobs.c.status == JobStatusEnum.COMPLETED.value,
                    jobs.c.completed_at >= yesterday_start,
                    jobs.c.completed_at < yesterday_end,
                    jobs.c.type == JobTypeEnum.SYNC.value,
                )
            )
            result = await self.db.execute(completed_yesterday_query)
            jobs_completed_yesterday = result.scalar() or 0

            # Jobs failed yesterday
            failed_yesterday_query = select(func.count(jobs.c.id)).where(
                and_(
                    jobs.c.status.in_(
                        [
                            JobStatusEnum.FAILED.value,
                            JobStatusEnum.FAILED_PERMANENT.value,
                        ]
                    ),
                    jobs.c.completed_at >= yesterday_start,
                    jobs.c.completed_at < yesterday_end,
                    jobs.c.type == JobTypeEnum.SYNC.value,
                )
            )
            result = await self.db.execute(failed_yesterday_query)
            jobs_failed_yesterday = result.scalar() or 0

            # Pending jobs
            pending_query = select(func.count(jobs.c.id)).where(
                and_(
                    jobs.c.status == JobStatusEnum.PENDING.value,
                    jobs.c.type == JobTypeEnum.SYNC.value,
                )
            )
            result = await self.db.execute(pending_query)
            pending_jobs = result.scalar() or 0

            # Stuck consumers (pending status > 24h)
            stuck_query = select(func.count(consumers.c.id)).where(
                and_(
                    consumers.c.status == ConsumerStatus.PENDING.value,
                    consumers.c.created_at < stuck_cutoff,
                )
            )
            result = await self.db.execute(stuck_query)
            stuck_consumers = result.scalar() or 0

            stats = {
                "jobs_created_today": jobs_created_today,
                "jobs_completed_yesterday": jobs_completed_yesterday,
                "jobs_failed_yesterday": jobs_failed_yesterday,
                "pending_jobs": pending_jobs,
                "stuck_consumers": stuck_consumers,
            }

            logger.debug(f"Daily stats: {stats}")
            return stats

        except Exception as e:
            logger.error(f"Failed to get daily stats: {str(e)}")
            raise DatabaseError(f"Failed to get daily stats: {str(e)}")
