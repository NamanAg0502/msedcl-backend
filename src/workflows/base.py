"""Base workflow class with common functionality"""

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Optional
from uuid import UUID

import structlog

if TYPE_CHECKING:
    from src.worker.queue import JobQueue


class BaseWorkflow(ABC):
    """
    Base class for all workflows.

    Provides common functionality for workflow execution,
    error handling, logging, and stage tracking.
    """

    def __init__(
        self, job_id: Optional[UUID] = None, queue: Optional["JobQueue"] = None
    ):
        """Initialize base workflow.

        Args:
            job_id: Optional job ID for stage tracking
            queue: Optional job queue for stage updates
        """
        self.log = structlog.get_logger(self.__class__.__name__)
        self._job_id = job_id
        self._queue = queue

    async def _update_stage(self, stage: str) -> None:
        """Update workflow stage if queue is available.

        Args:
            stage: Stage value from WorkflowStage enum
        """
        if self._queue and self._job_id:
            try:
                await self._queue.update_stage(self._job_id, stage)
                self.log.debug(f"Stage updated: {stage}", job_id=str(self._job_id))
            except Exception as e:
                self.log.warning(f"Failed to update stage: {e}")

    @abstractmethod
    async def execute(self, *args, **kwargs) -> Any:
        """Execute the workflow.

        Must be implemented by subclasses.

        Returns:
            Workflow result (varies by workflow type)

        Raises:
            Exception: If workflow fails
        """
        pass

    def _log_workflow_start(self, workflow_name: str, **context) -> None:
        """Log workflow start with context.

        Args:
            workflow_name: Name of the workflow
            **context: Additional context to log
        """
        self.log.info(
            f"Starting {workflow_name} workflow",
            workflow=workflow_name,
            **context,
        )

    def _log_workflow_complete(self, workflow_name: str, **context) -> None:
        """Log workflow completion with context.

        Args:
            workflow_name: Name of the workflow
            **context: Additional context to log
        """
        self.log.info(
            f"{workflow_name} workflow completed successfully",
            workflow=workflow_name,
            **context,
        )

    def _log_workflow_error(
        self,
        workflow_name: str,
        error: Exception,
        **context,
    ) -> None:
        """Log workflow error with context.

        Args:
            workflow_name: Name of the workflow
            error: Exception that occurred
            **context: Additional context to log
        """
        self.log.error(
            f"{workflow_name} workflow failed",
            workflow=workflow_name,
            error=str(error),
            **context,
            exc_info=True,
        )
