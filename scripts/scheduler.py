"""
Scheduler for MSEDCL sync jobs.

Run daily at midnight via cron.

Usage:
    python -m scripts.scheduler

Cron entry:
    0 0 * * * cd /path/to/project && python -m scripts.scheduler >> /var/log/msedcl/scheduler.log 2>&1
"""

import asyncio
import sys
from datetime import date, timedelta

from src.core.database import db
from src.core.logging import get_logger
from src.services.job import JobService

logger = get_logger(__name__)


async def create_sync_jobs() -> int:
    """
    Create sync jobs for consumers due for bill check.

    Due criteria:
    - status = 'active'
    - last_bill_date is NULL OR last_bill_date + 37 days <= today
    - No pending/processing job exists for consumer

    Returns: number of jobs created
    """
    try:
        async with db.get_session() as session:
            job_service = JobService(session)

            # Get consumers due for sync
            consumer_ids = await job_service.get_consumers_due_for_sync(
                days_threshold=37
            )

            if not consumer_ids:
                logger.info("No consumers due for sync")
                return 0

            # Create jobs in bulk
            created_count = await job_service.create_sync_jobs_bulk(consumer_ids)

            logger.info(f"Created {created_count} sync jobs")
            return created_count

    except Exception as e:
        logger.error(f"Failed to create sync jobs: {str(e)}", exc_info=True)
        raise


async def cleanup_old_jobs() -> int:
    """
    Clean up old completed/failed jobs.

    Delete jobs where:
    - status in ('completed', 'failed', 'failed_permanent')
    - created_at < 30 days ago

    Returns: number of jobs deleted
    """
    try:
        async with db.get_session() as session:
            job_service = JobService(session)
            deleted_count = await job_service.delete_old_jobs(days_old=30)

            logger.info(f"Cleaned up {deleted_count} old jobs")
            return deleted_count

    except Exception as e:
        logger.error(f"Failed to cleanup old jobs: {str(e)}", exc_info=True)
        raise


async def reset_stale_waiting_jobs() -> int:
    """
    Reset waiting_retry jobs that are too old.

    If waiting_retry job is > 24 hours old:
    - Reset attempt to 0
    - Set status to 'pending'
    - Clear retry_after

    Returns: number of jobs reset
    """
    try:
        async with db.get_session() as session:
            job_service = JobService(session)
            reset_count = await job_service.reset_stale_waiting_jobs()

            if reset_count > 0:
                logger.info(f"Reset {reset_count} stale waiting_retry jobs")

            return reset_count

    except Exception as e:
        logger.error(f"Failed to reset stale waiting jobs: {str(e)}", exc_info=True)
        raise


async def send_daily_report() -> None:
    """
    Send daily summary (optional, can be simple log).

    Include:
    - Jobs created today
    - Jobs completed yesterday
    - Jobs failed yesterday
    - Consumers due for sync
    - Any consumers stuck in 'pending' status > 24h
    """
    try:
        async with db.get_session() as session:
            job_service = JobService(session)
            stats = await job_service.get_daily_stats()

            # Get consumers due for sync (for report)
            consumer_ids = await job_service.get_consumers_due_for_sync(
                days_threshold=37
            )

            logger.info("=" * 60)
            logger.info("DAILY SCHEDULER REPORT")
            logger.info("=" * 60)
            logger.info(f"Jobs created today: {stats['jobs_created_today']}")
            logger.info(
                f"Jobs completed yesterday: {stats['jobs_completed_yesterday']}"
            )
            logger.info(f"Jobs failed yesterday: {stats['jobs_failed_yesterday']}")
            logger.info(f"Pending jobs: {stats['pending_jobs']}")
            logger.info(f"Consumers due for sync: {len(consumer_ids)}")
            logger.info(f"Stuck consumers (pending > 24h): {stats['stuck_consumers']}")
            logger.info("=" * 60)

    except Exception as e:
        logger.error(f"Failed to generate daily report: {str(e)}", exc_info=True)
        # Don't raise - report failure shouldn't fail the scheduler


async def main() -> None:
    """
    Main scheduler entry point.

    Steps:
    1. Initialize database connection
    2. Create sync jobs
    3. Cleanup old jobs
    4. Reset stale waiting jobs
    5. Generate report
    6. Close connections
    """
    exit_code = 0

    try:
        logger.info("Starting scheduler...")

        # Initialize database
        await db.initialize()

        # Run scheduler tasks
        jobs_created = await create_sync_jobs()
        jobs_deleted = await cleanup_old_jobs()
        jobs_reset = await reset_stale_waiting_jobs()

        # Generate report
        await send_daily_report()

        logger.info(
            f"Scheduler completed: "
            f"created={jobs_created}, "
            f"deleted={jobs_deleted}, "
            f"reset={jobs_reset}"
        )

    except Exception as e:
        logger.error(f"Scheduler failed: {str(e)}", exc_info=True)
        exit_code = 1

    finally:
        # Close database connection
        try:
            await db.close()
        except Exception as e:
            logger.error(f"Failed to close database: {str(e)}")

    # Exit with appropriate code
    sys.exit(exit_code)


if __name__ == "__main__":
    asyncio.run(main())
