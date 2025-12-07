"""Base workflow class with common functionality"""

from abc import ABC, abstractmethod
from typing import Any, Optional
from uuid import UUID

import structlog


class BaseWorkflow(ABC):
    """
    Base class for all workflows.

    Provides common functionality for workflow execution,
    error handling, and logging.
    """

    def __init__(self):
        """Initialize base workflow."""
        self.log = structlog.get_logger(self.__class__.__name__)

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
