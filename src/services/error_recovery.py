"""Error recovery and resilience mechanisms for bill download operations"""

from uuid import UUID
from typing import Optional, Callable, Tuple, Any
from datetime import datetime, timedelta
import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.automation.session_manager import SessionManager
from src.core.logging import get_logger
from src.models.tables import consumers
from sqlalchemy import select, update

logger = get_logger(__name__)


class ErrorRecoveryService:
    """Service for handling errors and implementing recovery strategies.

    Provides:
    - Retry logic with exponential backoff
    - Session expiry handling and re-authentication
    - Error categorization and fallback strategies
    - Failure logging and tracking
    """

    def __init__(
        self,
        db: AsyncSession,
        session_manager: SessionManager,
    ):
        """Initialize error recovery service.

        Args:
            db: Database session
            session_manager: Session manager instance
        """
        self.db = db
        self.session_manager = session_manager
        self.log = structlog.get_logger(__name__)

    async def retry_with_exponential_backoff(
        self,
        operation: Callable,
        consumer_id: UUID,
        max_retries: int = 3,
        initial_delay_ms: int = 1000,
        max_delay_ms: int = 30000,
        operation_name: str = "operation",
    ) -> Tuple[bool, Optional[Any], Optional[str]]:
        """Execute operation with exponential backoff retry logic.

        Retries on transient failures with exponential backoff:
        - Retry 1: 1 second wait
        - Retry 2: 2 seconds wait
        - Retry 3: 4 seconds wait (capped at max_delay_ms)

        Args:
            operation: Async callable to execute
            consumer_id: Consumer UUID for context
            max_retries: Maximum number of retry attempts
            initial_delay_ms: Initial delay in milliseconds
            max_delay_ms: Maximum delay in milliseconds
            operation_name: Name for logging

        Returns:
            Tuple of (success, result, error_message)
        """
        import asyncio

        delay_ms = initial_delay_ms
        last_error = None

        for attempt in range(max_retries + 1):
            try:
                self.log.info(
                    f"Executing {operation_name}",
                    consumer_id=str(consumer_id),
                    attempt=attempt + 1,
                    max_retries=max_retries + 1,
                )

                result = await operation()
                self.log.info(
                    f"{operation_name} succeeded",
                    consumer_id=str(consumer_id),
                    attempt=attempt + 1,
                )
                return (True, result, None)

            except Exception as e:
                last_error = str(e)
                self.log.warning(
                    f"{operation_name} failed",
                    consumer_id=str(consumer_id),
                    attempt=attempt + 1,
                    error=last_error,
                    will_retry=attempt < max_retries,
                )

                if attempt < max_retries:
                    # Wait before retry with exponential backoff
                    await asyncio.sleep(delay_ms / 1000)
                    delay_ms = min(delay_ms * 2, max_delay_ms)
                else:
                    # All retries exhausted
                    self.log.error(
                        f"{operation_name} failed after all retries",
                        consumer_id=str(consumer_id),
                        max_retries=max_retries,
                        final_error=last_error,
                    )

        return (False, None, last_error)

    async def handle_session_expiry(
        self,
        consumer_id: UUID,
        error: Exception,
    ) -> bool:
        """Handle session expiry by invalidating and marking for re-authentication.

        Args:
            consumer_id: Consumer UUID
            error: Exception that triggered expiry

        Returns:
            True if session was invalidated, False otherwise
        """
        try:
            error_msg = str(error).lower()

            # Check if error indicates session expiry
            expiry_indicators = [
                "redirected to login",
                "session expired",
                "session invalid",
                "login required",
                "unauthorized",
                "401",
                "403",
            ]

            is_expiry = any(indicator in error_msg for indicator in expiry_indicators)

            if not is_expiry:
                return False

            self.log.warning(
                "Session expiry detected",
                consumer_id=str(consumer_id),
                error=error_msg,
            )

            # Invalidate the session
            await self.session_manager.delete_session(consumer_id)

            self.log.info(
                "Session invalidated due to expiry",
                consumer_id=str(consumer_id),
            )
            return True

        except Exception as e:
            self.log.error(
                "Error handling session expiry",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            return False

    async def categorize_error(
        self,
        error: Exception,
    ) -> str:
        """Categorize error to determine recovery strategy.

        Returns one of:
        - "transient": Temporary network/timing issues, retry
        - "session_expired": Session invalid, need re-login
        - "rate_limited": Rate limit hit, wait and retry
        - "page_not_found": Navigation failed, skip
        - "parse_error": Data extraction failed, log and continue
        - "unknown": Unknown error, log and mark for investigation
        """
        error_msg = str(error).lower()

        # Session expiry indicators
        session_expiry = [
            "login required",
            "session expired",
            "unauthorized",
            "redirected",
            "401",
            "403",
        ]
        if any(indicator in error_msg for indicator in session_expiry):
            return "session_expired"

        # Rate limiting indicators
        rate_limit = ["429", "rate limit", "too many requests", "throttled"]
        if any(indicator in error_msg for indicator in rate_limit):
            return "rate_limited"

        # Transient errors (timeouts, connection issues)
        transient = [
            "timeout",
            "connection",
            "network",
            "econnreset",
            "enotfound",
            "temporary",
        ]
        if any(indicator in error_msg for indicator in transient):
            return "transient"

        # Page/navigation errors
        page_error = [
            "page not found",
            "404",
            "navigate",
            "navigation failed",
            "page closed",
        ]
        if any(indicator in error_msg for indicator in page_error):
            return "page_not_found"

        # Parsing errors
        parse_error = [
            "parse",
            "extract",
            "no element",
            "selector",
            "beautifulsoup",
            "regex",
        ]
        if any(indicator in error_msg for indicator in parse_error):
            return "parse_error"

        return "unknown"

    async def record_failure(
        self,
        consumer_id: UUID,
        operation: str,
        error: Exception,
        error_category: str,
    ) -> None:
        """Record failure in database for monitoring and analytics.

        Args:
            consumer_id: Consumer UUID
            operation: Operation that failed (e.g., "download_bills")
            error: Exception that occurred
            error_category: Category of error
        """
        try:
            # Log structurally for monitoring
            self.log.error(
                "Operation failed",
                consumer_id=str(consumer_id),
                operation=operation,
                error_category=error_category,
                error=str(error),
                timestamp=datetime.utcnow().isoformat(),
            )

            # TODO: Store in failure_logs table for analytics
            # This would be implemented once failure_logs table is
            # properly integrated with the service

        except Exception as e:
            self.log.error(
                "Error recording failure",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )

    async def get_retry_delay_for_category(self, category: str) -> int:
        """Get recommended retry delay for error category.

        Args:
            category: Error category from categorize_error()

        Returns:
            Delay in milliseconds
        """
        delays = {
            "transient": 2000,  # Transient errors - quick retry
            "rate_limited": 10000,  # Rate limit - wait longer
            "session_expired": 0,  # Session expired - require re-login
            "page_not_found": 0,  # Page error - skip this bill
            "parse_error": 0,  # Parse error - skip this bill
            "unknown": 5000,  # Unknown - moderate wait
        }
        return delays.get(category, 5000)

    async def should_continue_after_error(
        self,
        error_category: str,
        attempt_count: int,
        max_attempts: int,
    ) -> bool:
        """Determine if operation should continue after error.

        Args:
            error_category: Category of error
            attempt_count: Current attempt number
            max_attempts: Maximum attempts allowed

        Returns:
            True if operation should retry/continue, False if should abort
        """
        # Abort on session expiry (need fresh login)
        if error_category == "session_expired":
            return False

        # Skip individual bill on parse errors but continue with next
        if error_category == "parse_error":
            return True

        # Skip individual bill on page errors but continue with next
        if error_category == "page_not_found":
            return True

        # Retry on transient and rate limit errors
        if error_category in ["transient", "rate_limited"]:
            return attempt_count < max_attempts

        # For unknown errors, continue with next but track it
        if error_category == "unknown":
            return True

        return False

    async def mark_consumer_for_review(
        self,
        consumer_id: UUID,
        reason: str,
    ) -> None:
        """Mark consumer for manual review due to repeated failures.

        Args:
            consumer_id: Consumer UUID
            reason: Reason for review
        """
        try:
            # Update consumer's failure reason
            stmt = (
                update(consumers)
                .where(consumers.c.id == consumer_id)
                .values(
                    failure_reason=reason,
                    updated_at=datetime.utcnow(),
                )
            )
            await self.db.execute(stmt)
            await self.db.commit()

            self.log.warning(
                "Consumer marked for review",
                consumer_id=str(consumer_id),
                reason=reason,
            )

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Error marking consumer for review",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )

    async def check_consumer_error_threshold(
        self,
        consumer_id: UUID,
        threshold: int = 5,
    ) -> bool:
        """Check if consumer has exceeded error threshold (for auto-suspension).

        Currently this is a placeholder - would be implemented with
        proper failure tracking in database.

        Args:
            consumer_id: Consumer UUID
            threshold: Error count threshold

        Returns:
            True if threshold exceeded
        """
        # TODO: Implement with proper failure tracking
        # For now, this is a placeholder
        return False
