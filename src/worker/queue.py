"""Job queue manager with FOR UPDATE SKIP LOCKED"""

import traceback
from datetime import datetime, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, insert, or_, select, text, update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from src.core.logging import get_logger
from src.models.enums import ErrorType, JobStatus, JobType
from src.models.tables import failure_logs, jobs

logger = get_logger(__name__)


class JobQueue:
    """Manages job queue operations with FOR UPDATE SKIP LOCKED"""

    def __init__(self, db_url: str, worker_id: str):
        self.db_url = db_url
        self.worker_id = worker_id
        self.engine: Optional[AsyncEngine] = None
        self.session_factory: Optional[async_sessionmaker[AsyncSession]] = None

    async def connect(self) -> None:
        """Initialize database connection"""
        try:
            # Get settings to check for custom schema
            from src.core.config import get_settings

            settings = get_settings()

            # Configure server settings with schema if specified
            server_settings = {"application_name": f"worker-{self.worker_id}"}
            if settings.DATABASE_SCHEMA and settings.DATABASE_SCHEMA != "public":
                server_settings["search_path"] = f"{settings.DATABASE_SCHEMA}, public"

            self.engine = create_async_engine(
                self.db_url,
                echo=False,
                poolclass=None,
                pool_size=2,
                max_overflow=5,
                connect_args={"server_settings": server_settings},
            )

            self.session_factory = async_sessionmaker(
                self.engine,
                class_=AsyncSession,
                expire_on_commit=False,
                autocommit=False,
                autoflush=False,
            )

            logger.info(f"Worker {self.worker_id} connected to database")
        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            raise

    async def disconnect(self) -> None:
        """Close database connection"""
        if self.engine:
            await self.engine.dispose()
            logger.info(f"Worker {self.worker_id} disconnected from database")

    async def _get_session(self) -> AsyncSession:
        """Get a database session"""
        if not self.session_factory:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self.session_factory()

    async def claim_next(self) -> Optional[dict]:
        """
        Claim next job using FOR UPDATE SKIP LOCKED.
        Returns raw job dict or None.
        """
        async with await self._get_session() as session:
            try:
                # Query for pending jobs that are ready to be retried
                # Order by priority DESC, then created_at ASC
                now = datetime.utcnow()

                query = (
                    select(jobs)
                    .where(
                        and_(
                            jobs.c.status == JobStatus.PENDING.value,
                            or_(
                                jobs.c.retry_after.is_(None),
                                jobs.c.retry_after <= now,
                            ),
                        )
                    )
                    .order_by(jobs.c.priority.desc(), jobs.c.created_at.asc())
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )

                result = await session.execute(query)
                row = result.fetchone()

                if not row:
                    return None

                # Update job to processing status
                new_attempt = (row.attempt or 0) + 1
                update_stmt = (
                    update(jobs)
                    .where(jobs.c.id == row.id)
                    .values(
                        status=JobStatus.PROCESSING.value,
                        claimed_at=now,
                        claimed_by=self.worker_id,
                        started_at=now,
                        attempt=new_attempt,
                    )
                )

                await session.execute(update_stmt)
                await session.commit()

                # Convert row to dict
                job_dict = {
                    "id": row.id,
                    "type": row.type,
                    "consumer_id": row.consumer_id,
                    "bill_id": row.bill_id,  # For parsing jobs
                    "status": JobStatus.PROCESSING.value,
                    "priority": row.priority,
                    "attempt": new_attempt,
                    "retry_after": row.retry_after,
                    "claimed_at": now,
                    "claimed_by": self.worker_id,
                    "error_message": row.error_message,
                    "error_code": row.error_code,
                    "bills_pending": row.bills_pending or [],
                    "bills_completed": row.bills_completed or [],
                    "started_at": now,
                    "created_at": row.created_at,
                }

                logger.info(
                    f"Claimed job {job_dict['id']} "
                    f"(type={job_dict['type']}, consumer={job_dict['consumer_id']})"
                )

                return job_dict

            except Exception as e:
                await session.rollback()
                logger.error(f"Error claiming job: {e}")
                raise

    async def complete(self, job_id: UUID) -> None:
        """Mark job as completed"""
        async with await self._get_session() as session:
            try:
                now = datetime.utcnow()

                update_stmt = (
                    update(jobs)
                    .where(jobs.c.id == job_id)
                    .values(
                        status=JobStatus.COMPLETED.value,
                        completed_at=now,
                    )
                )

                await session.execute(update_stmt)
                await session.commit()

                logger.info(f"Job {job_id} marked as completed")

            except Exception as e:
                await session.rollback()
                logger.error(f"Error completing job {job_id}: {e}")
                raise

    async def fail(
        self,
        job_id: UUID,
        error_type: str,
        error_code: str,
        error_message: str,
        stack_trace: Optional[str] = None,
        permanent: bool = False,
    ) -> None:
        """
        Handle job failure with retry logic.
        - Insert into failure_logs
        - Update job status based on attempt count and permanence
        - Calculate retry_after for sync jobs
        """
        async with await self._get_session() as session:
            try:
                # Get job details
                job_query = select(jobs).where(jobs.c.id == job_id)
                job_result = await session.execute(job_query)
                job = job_result.fetchone()

                if not job:
                    logger.warning(f"Job {job_id} not found for failure handling")
                    return

                # Insert failure log
                failure_log_stmt = insert(failure_logs).values(
                    job_id=job_id,
                    consumer_id=job.consumer_id,
                    error_type=error_type,  # Use string directly, not ErrorType enum
                    error_code=error_code,
                    error_message=error_message,
                    stack_trace=stack_trace,
                    context=None,  # Can be extended with additional context
                )

                await session.execute(failure_log_stmt)

                # Determine new status and retry logic
                max_attempts = 3 if permanent else 5
                new_status = (
                    JobStatus.FAILED_PERMANENT.value
                    if permanent or job.attempt >= max_attempts
                    else JobStatus.WAITING_RETRY.value
                )

                # Calculate retry_after (exponential backoff)
                retry_after = None
                if new_status == JobStatus.WAITING_RETRY.value:
                    # Exponential backoff: 2^attempt minutes, max 24 hours
                    backoff_minutes = min(2**job.attempt, 1440)
                    retry_after = datetime.utcnow() + timedelta(minutes=backoff_minutes)

                # Update job
                update_stmt = (
                    update(jobs)
                    .where(jobs.c.id == job_id)
                    .values(
                        status=new_status,
                        error_message=error_message,
                        error_code=error_code,
                        retry_after=retry_after,
                        completed_at=datetime.utcnow(),
                    )
                )

                await session.execute(update_stmt)
                await session.commit()

                logger.warning(
                    f"Job {job_id} failed: {error_code} "
                    f"(attempt {job.attempt}, permanent={permanent})"
                )

            except Exception as e:
                await session.rollback()
                logger.error(f"Error handling job failure {job_id}: {e}")
                raise

    async def update_progress(
        self,
        job_id: UUID,
        bills_completed: list[str],
        bills_pending: list[str],
    ) -> None:
        """Update partial progress"""
        async with await self._get_session() as session:
            try:
                update_stmt = (
                    update(jobs)
                    .where(jobs.c.id == job_id)
                    .values(
                        bills_completed=bills_completed,
                        bills_pending=bills_pending,
                    )
                )

                await session.execute(update_stmt)
                await session.commit()

                logger.debug(
                    f"Job {job_id} progress: "
                    f"{len(bills_completed)} completed, "
                    f"{len(bills_pending)} pending"
                )

            except Exception as e:
                await session.rollback()
                logger.error(f"Error updating progress for job {job_id}: {e}")
                raise

    async def heartbeat(self, job_id: UUID) -> None:
        """Update claimed_at to prevent stuck job recovery"""
        async with await self._get_session() as session:
            try:
                update_stmt = (
                    update(jobs)
                    .where(jobs.c.id == job_id)
                    .values(claimed_at=datetime.utcnow())
                )

                await session.execute(update_stmt)
                await session.commit()

            except Exception as e:
                await session.rollback()
                logger.error(f"Error sending heartbeat for job {job_id}: {e}")

    async def update_stage(self, job_id: UUID, stage: str) -> None:
        """Update workflow stage for a job.

        Args:
            job_id: Job UUID
            stage: Stage value from WorkflowStage enum (e.g., 'reg_started')
        """
        async with await self._get_session() as session:
            try:
                update_stmt = (
                    update(jobs)
                    .where(jobs.c.id == job_id)
                    .values(
                        stage=stage,
                        claimed_at=datetime.utcnow(),  # Also update heartbeat
                    )
                )

                await session.execute(update_stmt)
                await session.commit()

                logger.debug(f"Job {job_id} stage updated to: {stage}")

            except Exception as e:
                await session.rollback()
                logger.error(f"Error updating stage for job {job_id}: {e}")

    async def create_parsing_job(
        self,
        consumer_id: UUID,
        bill_id: UUID,
        priority: int = 1,
    ) -> UUID:
        """Create a new parsing job for a bill.

        Args:
            consumer_id: Consumer UUID
            bill_id: Bill UUID to parse
            priority: Job priority (default 1)

        Returns:
            Created job UUID
        """
        async with await self._get_session() as session:
            try:
                from uuid import uuid4

                job_id = uuid4()

                insert_stmt = insert(jobs).values(
                    id=job_id,
                    type=JobType.PARSING.value,
                    consumer_id=consumer_id,
                    bill_id=bill_id,
                    status=JobStatus.PENDING.value,
                    priority=priority,
                    attempt=0,
                )

                await session.execute(insert_stmt)
                await session.commit()

                logger.info(
                    f"Created parsing job {job_id} for bill {bill_id}",
                    extra={
                        "job_id": str(job_id),
                        "bill_id": str(bill_id),
                        "consumer_id": str(consumer_id),
                    },
                )

                return job_id

            except Exception as e:
                await session.rollback()
                logger.error(f"Error creating parsing job: {e}")
                raise

    async def recover_stuck(self, timeout_minutes: int = 15) -> int:
        """Recover stuck jobs, return count"""
        async with await self._get_session() as session:
            try:
                cutoff_time = datetime.utcnow() - timedelta(minutes=timeout_minutes)

                # Find jobs that are processing but haven't been updated recently
                query = select(jobs).where(
                    and_(
                        jobs.c.status == JobStatus.PROCESSING.value,
                        jobs.c.claimed_at < cutoff_time,
                    )
                )

                result = await session.execute(query)
                stuck_jobs = result.fetchall()

                count = 0
                for job in stuck_jobs:
                    # Reset job to pending so it can be retried
                    update_stmt = (
                        update(jobs)
                        .where(jobs.c.id == job.id)
                        .values(
                            status=JobStatus.PENDING.value,
                            claimed_at=None,
                            claimed_by=None,
                            error_message=f"Job recovered: stuck for >{timeout_minutes} minutes",
                            error_code="STUCK_JOB",
                        )
                    )

                    await session.execute(update_stmt)
                    count += 1

                    logger.warning(
                        f"Recovered stuck job {job.id} "
                        f"(claimed by {job.claimed_by}, "
                        f"last update: {job.claimed_at})"
                    )

                await session.commit()

                if count > 0:
                    logger.info(f"Recovered {count} stuck job(s)")

                return count

            except Exception as e:
                await session.rollback()
                logger.error(f"Error recovering stuck jobs: {e}")
                return 0
