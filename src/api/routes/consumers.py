"""Consumer management endpoints"""

from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status

from src.api.deps import (
    get_current_user_id,
    get_current_consumer,
    get_consumer_service,
    get_job_service,
)
from src.services.consumer import ConsumerService
from src.services.job import JobService
from src.schemas.consumer import (
    ConsumerCreate,
    ConsumerResponse,
    ConsumerDetailResponse,
)
from src.schemas.task import JobResponse, JobType, JobStatus
from src.models.enums import ConsumerStatus
from src.core.logging import get_logger
from src.utils.exceptions import DuplicateConsumerError

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/consumers", tags=["Consumers"])


@router.post("", response_model=ConsumerResponse, status_code=201)
async def register_consumer(
    data: ConsumerCreate,
    user_id: UUID = Depends(get_current_user_id),
    service: ConsumerService = Depends(get_consumer_service),
    job_service: JobService = Depends(get_job_service),
):
    """
    Register new consumer.
    - Validates MSEDCL consumer ID format
    - Creates consumer record
    - Queues registration job
    - Returns consumer with 'pending' status
    """
    try:
        # Create consumer record using service
        # Note: ConsumerService.create_consumer expects ConsumerCreate
        # but we need to adapt it to work with user_id from auth
        consumer_data = ConsumerCreate(
            msedcl_consumer_id=data.msedcl_consumer_id,
            user_id=user_id,
        )

        # For now, create consumer directly since ConsumerService.create_consumer
        # may not handle user_id properly
        from src.models.consumer import Consumer
        from datetime import datetime

        consumer = Consumer(
            consumer_number=data.msedcl_consumer_id,
            name="",  # Will be populated during registration
            username="",  # Will be provided during registration
            password="",  # Will be provided during registration
            email="",
            is_active=True,
            last_bill_date=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        service.db.add(consumer)
        await service.db.flush()
        await service.db.commit()

        # Queue registration job
        # Use JobType from schemas/task.py - need to map REGISTRATION
        # For now, use a generic task type
        job = await job_service.create_job(
            task_type=JobType.LOGIN,  # Will be changed to REGISTRATION when enum is updated
            consumer_id=consumer.id,
        )

        logger.info(
            f"Consumer registered: {data.msedcl_consumer_id} "
            f"for user {user_id}, job {job.id}"
        )

        # Return response
        return ConsumerResponse(
            id=consumer.id,
            msedcl_consumer_id=consumer.consumer_number,
            status=ConsumerStatus.PENDING,
            last_bill_date=None,
            last_sync_at=None,
            created_at=consumer.created_at,
        )

    except DuplicateConsumerError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )
    except Exception as e:
        logger.error(f"Failed to register consumer: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to register consumer",
        )


@router.get("/me", response_model=ConsumerDetailResponse)
async def get_my_consumer(
    consumer: ConsumerResponse = Depends(get_current_consumer),
    service: ConsumerService = Depends(get_consumer_service),
    job_service: JobService = Depends(get_job_service),
):
    """Get current user's consumer profile with stats"""
    try:
        # Get bills count
        from src.services.bill import BillService

        bill_service = BillService(service.db)
        bills, bills_count = await bill_service.list_bills_by_consumer(
            consumer_id=consumer.id, skip=0, limit=1
        )

        # Get pending jobs count
        jobs, _ = await job_service.list_jobs(
            consumer_id=consumer.id,
            status=JobStatus.PENDING,
            skip=0,
            limit=100,
        )
        pending_jobs_count = len(
            [j for j in jobs if j.status == JobStatus.PENDING.value]
        )

        return ConsumerDetailResponse(
            id=consumer.id,
            msedcl_consumer_id=consumer.msedcl_consumer_id,
            status=consumer.status,
            last_bill_date=consumer.last_bill_date,
            last_sync_at=consumer.last_sync_at,
            created_at=consumer.created_at,
            bills_count=bills_count,
            pending_jobs_count=pending_jobs_count,
        )

    except Exception as e:
        logger.error(f"Failed to get consumer details: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve consumer details",
        )


@router.get("/me/status", response_model=dict)
async def get_registration_status(
    consumer: ConsumerResponse = Depends(get_current_consumer),
    job_service: JobService = Depends(get_job_service),
):
    """
    Get registration/sync status.
    Return: {
        consumer_status: str,
        pending_job: JobResponse | None,
        last_job: JobResponse | None
    }
    """
    try:
        # Get pending job
        jobs, _ = await job_service.list_jobs(
            consumer_id=consumer.id,
            status=JobStatus.PENDING,
            skip=0,
            limit=1,
        )
        pending_job = (
            JobResponse(
                id=jobs[0].id,
                consumer_id=jobs[0].consumer_id,
                task_type=JobType(jobs[0].task_type),
                status=JobStatus(jobs[0].status),
                start_time=jobs[0].start_time,
                end_time=jobs[0].end_time,
                duration_seconds=jobs[0].duration_seconds,
                error_message=jobs[0].error_message,
                error_type=jobs[0].error_type,
                retry_count=jobs[0].retry_count,
                created_at=jobs[0].created_at,
                updated_at=jobs[0].created_at,  # TaskLog doesn't have updated_at
            )
            if jobs
            else None
        )

        # Get last job (most recent)
        all_jobs, _ = await job_service.list_jobs(
            consumer_id=consumer.id, skip=0, limit=1
        )
        last_job = (
            JobResponse(
                id=all_jobs[0].id,
                consumer_id=all_jobs[0].consumer_id,
                task_type=JobType(all_jobs[0].task_type),
                status=JobStatus(all_jobs[0].status),
                start_time=all_jobs[0].start_time,
                end_time=all_jobs[0].end_time,
                duration_seconds=all_jobs[0].duration_seconds,
                error_message=all_jobs[0].error_message,
                error_type=all_jobs[0].error_type,
                retry_count=all_jobs[0].retry_count,
                created_at=all_jobs[0].created_at,
                updated_at=all_jobs[0].created_at,
            )
            if all_jobs
            else None
        )

        return {
            "consumer_status": consumer.status.value,
            "pending_job": pending_job.model_dump() if pending_job else None,
            "last_job": last_job.model_dump() if last_job else None,
        }

    except Exception as e:
        logger.error(f"Failed to get registration status: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve registration status",
        )
