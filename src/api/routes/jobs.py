"""
Unified Jobs API - All operations now create jobs instead of direct execution.

This replaces the old pattern where routes directly executed workflows.
Now all operations go through the job queue for better reliability and monitoring.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import get_db
from src.core.logging import get_logger
from src.core.rate_limit import RateLimits, limiter
from src.models.enums import JobType as JobTypeEnum
from src.repositories.consumer_repository import ConsumerRepository
from src.repositories.job_repository import JobRepository
from src.schemas.task import JobStatus, JobType
from src.utils.exceptions import (
    ConsumerNotFoundError,
    DatabaseError,
    DuplicateConsumerError,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/jobs", tags=["Jobs"])


# ============================================================================
# Request/Response Models
# ============================================================================


class CreateRegistrationJobRequest(BaseModel):
    """Request to create a registration job."""

    consumer_number: str = Field(
        ...,
        description="MSEDCL consumer number (12 digits)",
        min_length=12,
        max_length=12,
    )


class CreateSyncJobRequest(BaseModel):
    """Request to create a sync job for a consumer."""

    consumer_id: UUID = Field(..., description="Consumer UUID")


class BulkCreateSyncJobsRequest(BaseModel):
    """Request to create sync jobs for multiple consumers."""

    consumer_ids: Optional[list[UUID]] = Field(
        None,
        description="List of consumer UUIDs (if None, syncs all due consumers)",
    )


class JobResponse(BaseModel):
    """Response for job creation."""

    success: bool
    message: str
    job_id: UUID
    job_type: str
    consumer_id: Optional[UUID] = None
    timestamp: datetime


class BulkJobResponse(BaseModel):
    """Response for bulk job creation."""

    success: bool
    message: str
    jobs_created: int
    timestamp: datetime


class JobStatusResponse(BaseModel):
    """Response for job status query."""

    job_id: UUID
    job_type: str
    status: str
    consumer_id: Optional[UUID]
    created_at: datetime
    completed_at: Optional[datetime]
    error: Optional[str]
    result: Optional[dict]


# ============================================================================
# Registration Job Endpoints
# ============================================================================


@router.post(
    "/registration",
    response_model=JobResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create registration job",
    description="Creates a job to register a new consumer on MSEDCL portal",
)
@limiter.limit(RateLimits.JOBS_CREATE)
async def create_registration_job(
    request: Request,
    data: CreateRegistrationJobRequest,
    db: AsyncSession = Depends(get_db),
) -> JobResponse:
    """
    Create a registration job for a new consumer.

    This creates a job that will:
    1. Create consumer record in database
    2. Register on MSEDCL portal (with OTP)
    3. Login to portal (same session)
    4. Download ALL bills
    5. Upload PDFs to storage
    6. Update consumer status to ACTIVE

    The job will be picked up by a worker and executed asynchronously.

    Args:
        request: Registration request with consumer number
        db: Database session (injected)

    Returns:
        JobResponse with job ID and details

    Raises:
        HTTPException: If consumer already exists or validation fails
    """
    logger.info(f"Create registration job request: {data.consumer_number}")

    try:
        consumer_repo = ConsumerRepository(db)
        job_repo = JobRepository(db)

        # Check if consumer already exists
        try:
            existing = await consumer_repo.get_by_consumer_number(data.consumer_number)
            if existing:
                logger.warning(f"Consumer already exists: {data.consumer_number}")
                raise DuplicateConsumerError(
                    f"Consumer {data.consumer_number} already exists"
                )
        except Exception as e:
            # Rollback on error and re-raise
            await db.rollback()
            raise

        # Create consumer record (PENDING status)
        from src.core.config import settings
        from src.models.enums import ConsumerStatus
        from src.utils.login_name import (
            generate_default_password,
            generate_unique_login_name,
        )

        try:
            login_name = await generate_unique_login_name(db, data.consumer_number)
        except Exception as e:
            await db.rollback()
            raise

        # Use base GMAIL_ACCOUNT email (no plus addressing)
        email = settings.GMAIL_ACCOUNT

        # Get mobile number from settings or generate one
        mobile_number = getattr(settings, "DEFAULT_MOBILE_NUMBER", None)
        if not mobile_number:
            # Generate a default mobile number if not configured
            from src.utils.login_name import generate_mobile_number

            mobile_number = generate_mobile_number()

        # Create consumer with status as lowercase string
        # SafeEnum will handle conversion and the database will cast it to enum type
        consumer = await consumer_repo.create(
            {
                "msedcl_consumer_id": data.consumer_number,
                "login_name": login_name,
                "password_encrypted": generate_default_password(),
                "email_assigned": email,  # Base email address
                "mobile_number": mobile_number,  # Mobile number for registration
                "status": "pending",  # Lowercase string - will be cast to enum in DB
            }
        )

        # Create REGISTRATION job
        job = await job_repo.create_job(
            {
                "type": JobTypeEnum.REGISTRATION.value,
                "consumer_id": consumer.id,
                "status": "pending",
                "priority": 1,
                "attempt": 0,
            }
        )

        # Commit transaction to ensure data is persisted
        await db.commit()

        logger.info(
            f"Registration job created: job_id={job['id']}, consumer_id={consumer.id}"
        )

        return JobResponse(
            success=True,
            message=f"Registration job created for consumer {data.consumer_number}",
            job_id=job["id"],
            job_type="registration",
            consumer_id=consumer.id,
            timestamp=datetime.utcnow(),
        )

    except DuplicateConsumerError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )

    except Exception as e:
        logger.error(f"Failed to create registration job: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create registration job: {str(e)}",
        )


# ============================================================================
# Sync Job Endpoints
# ============================================================================


@router.post(
    "/sync",
    response_model=JobResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create sync job",
    description="Creates a job to sync bills for a consumer",
)
@limiter.limit(RateLimits.JOBS_CREATE)
async def create_sync_job(
    request: Request,
    data: CreateSyncJobRequest,
    db: AsyncSession = Depends(get_db),
) -> JobResponse:
    """
    Create a sync job for an existing consumer.

    This creates a job that will:
    1. Check if sync is due (37-day cycle)
    2. Login to portal
    3. Download LATEST bill only
    4. Upload to storage
    5. Update consumer.last_bill_date

    The job will be picked up by a worker and executed asynchronously.

    Args:
        request: Sync request with consumer ID
        db: Database session (injected)

    Returns:
        JobResponse with job ID and details

    Raises:
        HTTPException: If consumer not found
    """
    logger.info(f"Create sync job request: consumer_id={data.consumer_id}")

    try:
        consumer_repo = ConsumerRepository(db)
        job_repo = JobRepository(db)

        # Verify consumer exists
        consumer = await consumer_repo.get_by_id(data.consumer_id)
        if not consumer:
            raise ConsumerNotFoundError(f"Consumer {data.consumer_id} not found")

        # Create SYNC job
        job = await job_repo.create_job(
            {
                "type": JobTypeEnum.SYNC.value,
                "consumer_id": consumer.id,
                "status": "pending",
                "priority": 1,
                "attempt": 0,
            }
        )

        # Commit transaction to ensure data is persisted
        await db.commit()

        logger.info(f"Sync job created: job_id={job['id']}, consumer_id={consumer.id}")

        return JobResponse(
            success=True,
            message=f"Sync job created for consumer {consumer.msedcl_consumer_id}",
            job_id=job["id"],
            job_type="sync",
            consumer_id=consumer.id,
            timestamp=datetime.utcnow(),
        )

    except ConsumerNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )

    except Exception as e:
        logger.error(f"Failed to create sync job: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create sync job: {str(e)}",
        )


@router.post(
    "/sync/bulk",
    response_model=BulkJobResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create bulk sync jobs",
    description="Creates sync jobs for multiple consumers or all due consumers",
)
@limiter.limit(RateLimits.JOBS_BULK)
async def create_bulk_sync_jobs(
    request: Request,
    data: BulkCreateSyncJobsRequest,
    db: AsyncSession = Depends(get_db),
) -> BulkJobResponse:
    """
    Create sync jobs for multiple consumers.

    If consumer_ids is provided, creates jobs for those consumers.
    If consumer_ids is None, creates jobs for all consumers due for sync (37-day cycle).

    Args:
        request: Bulk sync request
        db: Database session (injected)

    Returns:
        BulkJobResponse with count of jobs created

    Raises:
        HTTPException: If operation fails
    """
    logger.info(
        f"Create bulk sync jobs request: consumer_ids={len(data.consumer_ids) if data.consumer_ids else 'ALL'}"
    )

    try:
        consumer_repo = ConsumerRepository(db)
        job_repo = JobRepository(db)

        # Determine which consumers to sync
        if data.consumer_ids:
            consumer_ids = data.consumer_ids
            logger.info(
                f"Creating sync jobs for {len(consumer_ids)} specified consumers"
            )
        else:
            # Get all consumers due for sync
            consumer_ids = await consumer_repo.get_consumers_due_for_sync()
            logger.info(f"Found {len(consumer_ids)} consumers due for sync")

        if not consumer_ids:
            return BulkJobResponse(
                success=True,
                message="No consumers to sync",
                jobs_created=0,
                timestamp=datetime.utcnow(),
            )

        # Bulk create sync jobs
        jobs_created = await job_repo.bulk_create_sync_jobs(consumer_ids)

        logger.info(f"Created {jobs_created} sync jobs")

        return BulkJobResponse(
            success=True,
            message=f"Created {jobs_created} sync jobs",
            jobs_created=jobs_created,
            timestamp=datetime.utcnow(),
        )

    except Exception as e:
        logger.error(f"Failed to create bulk sync jobs: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create bulk sync jobs: {str(e)}",
        )


# ============================================================================
# Job Status Endpoints
# ============================================================================


@router.get(
    "/{job_id}",
    response_model=JobStatusResponse,
    summary="Get job status",
    description="Get the current status of a job",
)
@limiter.limit(RateLimits.READ_DEFAULT)
async def get_job_status(
    request: Request,
    job_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> JobStatusResponse:
    """
    Get the status of a job.

    Args:
        job_id: Job UUID
        db: Database session (injected)

    Returns:
        JobStatusResponse with job details

    Raises:
        HTTPException: If job not found
    """
    logger.info(f"Get job status request: job_id={job_id}")

    try:
        job_repo = JobRepository(db)

        job = await job_repo.get_job(job_id)
        if not job:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Job {job_id} not found",
            )

        return JobStatusResponse(
            job_id=job["id"],
            job_type=job["type"],
            status=job["status"],
            consumer_id=job.get("consumer_id"),
            created_at=job["created_at"],
            completed_at=job.get("completed_at"),
            error=job.get("error"),
            result=job.get("result"),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get job status: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get job status: {str(e)}",
        )
