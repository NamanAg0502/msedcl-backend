"""Job/Task service with distributed locking via FOR UPDATE SKIP LOCKED"""

from datetime import datetime, date, timedelta
from uuid import UUID
from sqlalchemy import select, and_, text, insert, delete, update, or_, func, exists
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.models.task_log import TaskLog
from src.models.tables import jobs, consumers
from src.models.enums import (
    JobStatus as JobStatusEnum,
    JobType as JobTypeEnum,
    ConsumerStatus,
)
from src.schemas.task import JobStatus, JobType
from src.utils.exceptions import (
    JobNotFoundError,
    DatabaseError,
)

logger = get_logger(__name__)


class JobService:
    """Service layer for job/task operations"""

    def __init__(self, db: AsyncSession):
        """Initialize job service

        Args:
            db: Async database session
        """
        self.db = db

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
            job = TaskLog(
                consumer_id=consumer_id,
                task_type=task_type,
                status=JobStatus.PENDING.value,
                start_time=datetime.utcnow(),
            )

            self.db.add(job)
            await self.db.flush()
            await self.db.commit()

            logger.info(
                f"Created job: {job.id} ({task_type}) for consumer {consumer_id}"
            )
            return job

        except Exception as e:
            await self.db.rollback()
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
            query = select(TaskLog).where(TaskLog.id == job_id)
            result = await self.db.execute(query)
            job = result.scalar_one_or_none()

            if not job:
                logger.warning(f"Job not found: {job_id}")
                raise JobNotFoundError(f"Job {job_id} not found")

            return job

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
            job = await self.get_job_by_id(job_id)

            job.status = status.value
            job.end_time = datetime.utcnow()

            # Calculate duration
            if job.start_time and job.end_time:
                duration = (job.end_time - job.start_time).total_seconds()
                job.duration_seconds = duration

            if error_message is not None:
                job.error_message = error_message
            if error_type is not None:
                job.error_type = error_type
            if retry_count is not None:
                job.retry_count = retry_count
            if result_data is not None:
                job.result_data = result_data

            await self.db.flush()
            await self.db.commit()

            logger.info(
                f"Updated job status: {job_id} -> {status.value} "
                f"({job.duration_seconds}s)"
            )
            return job

        except JobNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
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
            job.status = JobStatus.RETRY.value
            job.retry_count += 1
            job.end_time = datetime.utcnow()

            if error_message:
                job.error_message = error_message

            # Calculate duration
            if job.start_time and job.end_time:
                duration = (job.end_time - job.start_time).total_seconds()
                job.duration_seconds = duration

            await self.db.flush()
            await self.db.commit()

            logger.info(f"Marked job for retry: {job_id} (attempt {job.retry_count})")
            return job

        except JobNotFoundError:
            raise
        except Exception as e:
            await self.db.rollback()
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
    # Scheduler methods (work with jobs table, not TaskLog)
    # ============================================================================

    async def get_consumers_due_for_sync(self, days_threshold: int = 37) -> list[UUID]:
        """Get consumer IDs due for sync.

        Query:
        SELECT c.id
        FROM consumers c
        WHERE c.status = 'active'
          AND (c.last_bill_date IS NULL OR c.last_bill_date + interval '{days} days' <= CURRENT_DATE)
          AND NOT EXISTS (
              SELECT 1 FROM jobs j
              WHERE j.consumer_id = c.id
                AND j.type = 'sync'
                AND j.status IN ('pending', 'processing', 'waiting_retry')
          )

        Args:
            days_threshold: Number of days after last_bill_date to consider due

        Returns:
            List of consumer UUIDs due for sync

        Raises:
            DatabaseError: If query fails
        """
        try:
            # Subquery to check for existing pending/processing/waiting_retry jobs
            existing_jobs = select(jobs.c.id).where(
                and_(
                    jobs.c.consumer_id == consumers.c.id,
                    jobs.c.type == JobTypeEnum.SYNC.value,
                    jobs.c.status.in_(
                        [
                            JobStatusEnum.PENDING.value,
                            JobStatusEnum.PROCESSING.value,
                            JobStatusEnum.WAITING_RETRY.value,
                        ]
                    ),
                )
            )

            # Main query
            # If last_bill_date is NULL, consumer is due
            # If last_bill_date + days_threshold <= today, consumer is due
            # This means: last_bill_date <= today - days_threshold
            cutoff_date = date.today() - timedelta(days=days_threshold)

            query = select(consumers.c.id).where(
                and_(
                    consumers.c.status == ConsumerStatus.ACTIVE.value,
                    or_(
                        consumers.c.last_bill_date.is_(None),
                        consumers.c.last_bill_date <= cutoff_date,
                    ),
                    ~exists(existing_jobs),
                )
            )

            result = await self.db.execute(query)
            consumer_ids = [row[0] for row in result.fetchall()]

            logger.info(
                f"Found {len(consumer_ids)} consumers due for sync "
                f"(threshold: {days_threshold} days)"
            )
            return consumer_ids

        except Exception as e:
            logger.error(f"Failed to get consumers due for sync: {str(e)}")
            raise DatabaseError(f"Failed to get consumers due for sync: {str(e)}")

    async def create_sync_jobs_bulk(self, consumer_ids: list[UUID]) -> int:
        """Bulk create sync jobs.

        Skip consumers that already have pending/processing/waiting_retry jobs.

        Args:
            consumer_ids: List of consumer UUIDs to create jobs for

        Returns:
            Number of jobs created

        Raises:
            DatabaseError: If database operation fails
        """
        if not consumer_ids:
            logger.debug("No consumer IDs provided, skipping job creation")
            return 0

        try:
            # Find consumers that already have pending/processing/waiting_retry sync jobs
            existing_query = (
                select(jobs.c.consumer_id)
                .where(
                    and_(
                        jobs.c.consumer_id.in_(consumer_ids),
                        jobs.c.type == JobTypeEnum.SYNC.value,
                        jobs.c.status.in_(
                            [
                                JobStatusEnum.PENDING.value,
                                JobStatusEnum.PROCESSING.value,
                                JobStatusEnum.WAITING_RETRY.value,
                            ]
                        ),
                    )
                )
                .distinct()
            )
            result = await self.db.execute(existing_query)
            existing_consumer_ids = {row[0] for row in result.fetchall()}

            # Filter out consumers that already have jobs
            new_consumer_ids = [
                cid for cid in consumer_ids if cid not in existing_consumer_ids
            ]

            if not new_consumer_ids:
                logger.debug(
                    f"All {len(consumer_ids)} consumers already have pending jobs"
                )
                return 0

            # Prepare values for bulk insert
            values = [
                {
                    "type": JobTypeEnum.SYNC.value,
                    "consumer_id": consumer_id,
                    "status": JobStatusEnum.PENDING.value,
                    "priority": 1,
                    "attempt": 0,
                }
                for consumer_id in new_consumer_ids
            ]

            # Bulk insert
            stmt = insert(jobs).values(values)
            await self.db.execute(stmt)
            await self.db.commit()

            logger.info(
                f"Bulk created {len(new_consumer_ids)} sync jobs "
                f"(skipped {len(existing_consumer_ids)} with existing jobs)"
            )
            return len(new_consumer_ids)

        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to create sync jobs bulk: {str(e)}")
            raise DatabaseError(f"Failed to create sync jobs bulk: {str(e)}")

    async def delete_old_jobs(self, days_old: int = 30) -> int:
        """Delete completed/failed jobs older than X days.

        Args:
            days_old: Number of days to keep jobs

        Returns:
            Number of jobs deleted

        Raises:
            DatabaseError: If database operation fails
        """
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
        """Reset waiting_retry jobs that are too old.

        If waiting_retry job is > 24 hours old (based on updated_at):
        - Reset attempt to 0
        - Set status to 'pending'
        - Clear retry_after

        Returns:
            Number of jobs reset

        Raises:
            DatabaseError: If database operation fails
        """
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
        """Get stats for daily report.

        Returns:
            Dictionary with stats:
            {
                'jobs_created_today': int,
                'jobs_completed_yesterday': int,
                'jobs_failed_yesterday': int,
                'pending_jobs': int,
                'stuck_consumers': int  # pending status > 24h
            }

        Raises:
            DatabaseError: If query fails
        """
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
