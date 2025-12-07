"""Job repository for database operations.

This module handles basic job database operations.
Queue operations (claim, complete, fail) remain in worker/queue.py.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

import structlog
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.enums import JobStatus, JobType
from src.models.tables import jobs


class JobRepository:
    """Repository for job database operations.

    Note: This repository handles basic CRUD operations only.
    Queue-specific operations (claim, complete, fail) are in worker/queue.py.
    """

    def __init__(self, db: AsyncSession):
        """Initialize repository with database session.

        Args:
            db: Async SQLAlchemy session
        """
        self.db = db
        self.log = structlog.get_logger(__name__)

    async def create_job(self, job_data: dict) -> dict:
        """Create new job.

        Args:
            job_data: Dictionary with job fields

        Returns:
            Created job as dictionary

        Raises:
            Exception: If creation fails
        """
        try:
            # Ensure created_at is set
            if "created_at" not in job_data:
                job_data["created_at"] = datetime.utcnow()

            # Set defaults
            if "status" not in job_data:
                job_data["status"] = JobStatus.PENDING.value

            stmt = insert(jobs).values(**job_data).returning(jobs)
            result = await self.db.execute(stmt)
            await self.db.commit()

            row = result.fetchone()
            job = dict(row._mapping)

            self.log.info(
                "Job created",
                job_id=str(job["id"]),
                job_type=job["type"],
                consumer_id=str(job["consumer_id"]) if job.get("consumer_id") else None,
            )

            return job

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to create job",
                job_data=job_data,
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_job(self, job_id: UUID) -> Optional[dict]:
        """Get job by ID.

        Args:
            job_id: Job UUID

        Returns:
            Job as dictionary or None if not found
        """
        try:
            stmt = select(jobs).where(jobs.c.id == job_id)
            result = await self.db.execute(stmt)
            row = result.fetchone()

            if row:
                job = dict(row._mapping)
                self.log.debug("Job found", job_id=str(job_id))
                return job
            else:
                self.log.debug("Job not found", job_id=str(job_id))
                return None

        except Exception as e:
            self.log.error(
                "Failed to get job",
                job_id=str(job_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def update_job(self, job_id: UUID, updates: dict) -> dict:
        """Update job fields.

        Args:
            job_id: Job UUID
            updates: Dictionary of fields to update

        Returns:
            Updated job as dictionary

        Raises:
            Exception: If update fails or job not found
        """
        try:
            # Add updated_at timestamp
            updates["updated_at"] = datetime.utcnow()

            stmt = (
                update(jobs)
                .where(jobs.c.id == job_id)
                .values(**updates)
                .returning(jobs)
            )

            result = await self.db.execute(stmt)
            await self.db.commit()

            row = result.fetchone()
            if not row:
                raise ValueError(f"Job {job_id} not found")

            job = dict(row._mapping)

            self.log.info(
                "Job updated",
                job_id=str(job_id),
                fields=list(updates.keys()),
            )

            return job

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to update job",
                job_id=str(job_id),
                updates=updates,
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_pending_jobs(
        self, job_type: Optional[JobType] = None, limit: int = 100
    ) -> List[dict]:
        """Get pending jobs.

        Args:
            job_type: Filter by job type (optional)
            limit: Maximum number of results

        Returns:
            List of job dictionaries
        """
        try:
            stmt = (
                select(jobs)
                .where(jobs.c.status == JobStatus.PENDING)
                .order_by(jobs.c.priority.desc(), jobs.c.created_at.asc())
                .limit(limit)
            )

            if job_type:
                stmt = stmt.where(jobs.c.type == job_type)

            result = await self.db.execute(stmt)
            rows = result.fetchall()

            job_list = [dict(row._mapping) for row in rows]

            self.log.debug(
                "Retrieved pending jobs",
                count=len(job_list),
                job_type=job_type.value if job_type else "all",
                limit=limit,
            )

            return job_list

        except Exception as e:
            self.log.error(
                "Failed to get pending jobs",
                job_type=job_type,
                limit=limit,
                error=str(e),
                exc_info=True,
            )
            raise

    async def bulk_create_sync_jobs(self, consumer_ids: List[UUID]) -> int:
        """Create sync jobs for multiple consumers.

        Args:
            consumer_ids: List of consumer UUIDs

        Returns:
            Number of jobs created
        """
        if not consumer_ids:
            self.log.debug("No consumer IDs provided, skipping bulk job creation")
            return 0

        try:
            # Prepare job values
            job_values = [
                {
                    "type": JobType.SYNC.value,
                    "consumer_id": cid,
                    "status": JobStatus.PENDING.value,
                    "priority": 0,
                    "created_at": datetime.utcnow(),
                }
                for cid in consumer_ids
            ]

            stmt = insert(jobs).values(job_values)
            await self.db.execute(stmt)
            await self.db.commit()

            self.log.info(
                "Bulk sync jobs created",
                count=len(consumer_ids),
            )

            return len(consumer_ids)

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to bulk create sync jobs",
                consumer_count=len(consumer_ids),
                error=str(e),
                exc_info=True,
            )
            raise

    async def get_jobs_for_consumer(
        self, consumer_id: UUID, limit: int = 50, offset: int = 0
    ) -> List[dict]:
        """Get all jobs for a consumer.

        Args:
            consumer_id: Consumer UUID
            limit: Maximum number of results
            offset: Number of results to skip

        Returns:
            List of job dictionaries ordered by creation date descending
        """
        try:
            stmt = (
                select(jobs)
                .where(jobs.c.consumer_id == consumer_id)
                .order_by(jobs.c.created_at.desc())
                .limit(limit)
                .offset(offset)
            )

            result = await self.db.execute(stmt)
            rows = result.fetchall()

            job_list = [dict(row._mapping) for row in rows]

            self.log.debug(
                "Retrieved jobs for consumer",
                consumer_id=str(consumer_id),
                count=len(job_list),
                limit=limit,
                offset=offset,
            )

            return job_list

        except Exception as e:
            self.log.error(
                "Failed to get jobs for consumer",
                consumer_id=str(consumer_id),
                limit=limit,
                offset=offset,
                error=str(e),
                exc_info=True,
            )
            raise
