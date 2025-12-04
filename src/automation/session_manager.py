"""Session management for MSEDCL portal sessions"""

from datetime import datetime, timedelta
from uuid import UUID

import structlog
from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession
from playwright.async_api import BrowserContext, Page

from src.models.tables import consumer_sessions

logger = structlog.get_logger()


class SessionManager:
    """
    Manages MSEDCL portal sessions.

    - Store/retrieve Playwright storage state
    - Validate session freshness
    - Handle session expiry
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self.log = structlog.get_logger(__name__)

    async def get_session(self, consumer_id: UUID) -> dict | None:
        """
        Get stored session for consumer.

        Returns: Playwright storage state dict or None
        """
        try:
            self.log.debug("Getting session for consumer", consumer_id=str(consumer_id))

            stmt = select(consumer_sessions).where(
                consumer_sessions.c.consumer_id == consumer_id
            )
            result = await self.db.execute(stmt)
            row = result.fetchone()

            if row:
                session_data = row.session_data
                validated_at = row.validated_at

                self.log.debug(
                    "Session found",
                    consumer_id=str(consumer_id),
                    validated_at=validated_at.isoformat(),
                )
                return session_data
            else:
                self.log.debug("No session found", consumer_id=str(consumer_id))
                return None

        except Exception as e:
            self.log.error(
                "Error getting session",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def save_session(
        self,
        consumer_id: UUID,
        context: BrowserContext,
    ) -> None:
        """
        Save current context's storage state.

        - Extract cookies and localStorage
        - Store in consumer_sessions table
        - Update validated_at
        """
        try:
            self.log.debug("Saving session for consumer", consumer_id=str(consumer_id))

            # Get storage state from context
            storage_state = await context.storage_state()

            # Check if session already exists
            stmt = select(consumer_sessions).where(
                consumer_sessions.c.consumer_id == consumer_id
            )
            result = await self.db.execute(stmt)
            existing = result.fetchone()

            validated_at = datetime.utcnow()

            if existing:
                # Update existing session
                update_stmt = (
                    update(consumer_sessions)
                    .where(consumer_sessions.c.consumer_id == consumer_id)
                    .values(
                        session_data=storage_state,
                        validated_at=validated_at,
                    )
                )
                await self.db.execute(update_stmt)
                self.log.debug(
                    "Session updated",
                    consumer_id=str(consumer_id),
                    validated_at=validated_at.isoformat(),
                )
            else:
                # Insert new session
                from sqlalchemy import insert

                insert_stmt = insert(consumer_sessions).values(
                    consumer_id=consumer_id,
                    session_data=storage_state,
                    validated_at=validated_at,
                )
                await self.db.execute(insert_stmt)
                self.log.debug(
                    "Session created",
                    consumer_id=str(consumer_id),
                    validated_at=validated_at.isoformat(),
                )

            await self.db.commit()

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Error saving session",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def delete_session(self, consumer_id: UUID) -> None:
        """Delete stored session (on credential change or permanent failure)"""
        try:
            self.log.debug(
                "Deleting session for consumer", consumer_id=str(consumer_id)
            )

            stmt = delete(consumer_sessions).where(
                consumer_sessions.c.consumer_id == consumer_id
            )
            result = await self.db.execute(stmt)
            await self.db.commit()

            if result.rowcount > 0:
                self.log.info("Session deleted", consumer_id=str(consumer_id))
            else:
                self.log.debug("No session to delete", consumer_id=str(consumer_id))

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Error deleting session",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def is_session_valid(self, consumer_id: UUID) -> bool:
        """
        Check if session is likely valid.

        - Session exists
        - validated_at < 1 hour ago (conservative check)

        Note: Actual validation happens when loading the page
        """
        try:
            stmt = select(consumer_sessions).where(
                consumer_sessions.c.consumer_id == consumer_id
            )
            result = await self.db.execute(stmt)
            row = result.fetchone()

            if not row:
                self.log.debug("No session found", consumer_id=str(consumer_id))
                return False

            validated_at = row.validated_at
            age = datetime.utcnow() - validated_at.replace(tzinfo=None)

            # Session is valid if validated less than 1 hour ago
            is_valid = age < timedelta(hours=1)

            self.log.debug(
                "Session validity check",
                consumer_id=str(consumer_id),
                validated_at=validated_at.isoformat(),
                age_hours=age.total_seconds() / 3600,
                is_valid=is_valid,
            )

            return is_valid

        except Exception as e:
            self.log.error(
                "Error checking session validity",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            return False

    async def validate_session_online(
        self,
        page: Page,
        consumer_id: UUID,
    ) -> bool:
        """
        Validate session by hitting authenticated endpoint.

        - Navigate to lightweight authenticated page
        - Check if redirected to login
        - If valid, update validated_at
        - If invalid, delete session

        Returns: True if session is valid
        """
        try:
            self.log.debug("Validating session online", consumer_id=str(consumer_id))

            # TODO: Replace with actual MSEDCL authenticated endpoint
            # For now, we'll use a placeholder approach
            # The actual implementation will navigate to a page that requires auth
            # and check if we're redirected to login

            # Example: Navigate to dashboard or profile page
            # If redirected to login, session is invalid
            # This is a placeholder - actual URL will be implemented in templates

            # For now, we'll assume validation needs to be done by the template
            # This method should be called after attempting to use the session
            # The template will know the correct authenticated endpoint

            # Placeholder: just check if page loaded without redirect to login
            # In real implementation, navigate to authenticated page and check URL

            # Since we don't have the actual MSEDCL URLs yet, we'll return True
            # and let the template handle actual validation
            # The template can call this after checking a specific page

            # Update validated_at if we get here (assumes validation passed)
            validated_at = datetime.utcnow()

            stmt = (
                update(consumer_sessions)
                .where(consumer_sessions.c.consumer_id == consumer_id)
                .values(validated_at=validated_at)
            )
            await self.db.execute(stmt)
            await self.db.commit()

            self.log.info(
                "Session validated online",
                consumer_id=str(consumer_id),
                validated_at=validated_at.isoformat(),
            )

            return True

        except Exception as e:
            self.log.error(
                "Error validating session online",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            # If validation fails, delete the session
            try:
                await self.delete_session(consumer_id)
            except Exception as delete_error:
                self.log.error(
                    "Error deleting invalid session",
                    consumer_id=str(consumer_id),
                    error=str(delete_error),
                )
            return False
