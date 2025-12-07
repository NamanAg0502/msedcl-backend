"""Database connection and session management"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    AsyncEngine,
    create_async_engine,
    async_sessionmaker,
)
from sqlalchemy.pool import NullPool

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)


class DatabaseManager:
    """Manages database connections and sessions"""

    def __init__(self):
        self.engine: AsyncEngine | None = None
        self.async_session_factory: async_sessionmaker[AsyncSession] | None = None

    async def initialize(self) -> None:
        """Initialize database engine and session factory with asyncpg"""
        # Connection pool settings: min=2, max=10
        # pool_size=2 (minimum connections maintained)
        # max_overflow=8 (allows up to 8 additional connections beyond pool_size)
        # Total maximum connections = pool_size + max_overflow = 2 + 8 = 10
        pool_size = 2
        max_overflow = 8

        # Configure SSL for Supabase connections
        # Supabase requires SSL (equivalent to sslmode=require in psycopg2)
        server_settings = {"application_name": settings.APP_NAME}

        # Set search_path to use custom schema if specified
        # Include both custom schema and public so extension functions are accessible
        if settings.DATABASE_SCHEMA and settings.DATABASE_SCHEMA != "public":
            server_settings["search_path"] = f"{settings.DATABASE_SCHEMA}, public"
            logger.info(f"Database schema set to: {settings.DATABASE_SCHEMA} (with public for extensions)")

        connect_args = {
            "server_settings": server_settings,
            "timeout": 30,
            "command_timeout": 60,
        }

        # Supabase-specific configuration
        if (
            "supabase.co" in settings.DATABASE_URL
            or "supabase" in settings.DATABASE_URL.lower()
        ):
            # Supabase SSL configuration
            # For development: use SSL context that doesn't verify certificate
            # For production: download Supabase CA cert and verify properly
            import ssl

            ssl_context = ssl.create_default_context()
            # For development: allow self-signed certificates
            # TODO: In production, download Supabase CA cert and verify properly
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE

            connect_args["ssl"] = ssl_context

            # If using Connection Pooler (port 6543), disable prepared statements
            # asyncpg's prepared statements conflict with PgBouncer in transaction mode
            # Direct connection (port 5432) works fine with prepared statements
            if ":6543" in settings.DATABASE_URL:
                connect_args["statement_cache_size"] = (
                    0  # Disable prepared statements for pooler
                )

        self.engine = create_async_engine(
            settings.DATABASE_URL,
            echo=settings.DATABASE_ECHO,
            poolclass=NullPool if settings.ENVIRONMENT == "test" else None,
            pool_size=pool_size if settings.ENVIRONMENT != "test" else None,
            max_overflow=max_overflow if settings.ENVIRONMENT != "test" else None,
            pool_recycle=settings.DATABASE_POOL_RECYCLE,
            connect_args=connect_args,
        )

        self.async_session_factory = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
        )

        logger.info("Database engine initialized with asyncpg")

    async def close(self) -> None:
        """Close database engine"""
        if self.engine:
            await self.engine.dispose()
            logger.info("Database engine closed")

    async def health_check(self) -> bool:
        """Check database connectivity"""
        try:
            if not self.engine:
                logger.error("Database engine not initialized")
                return False

            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                logger.debug("Database health check passed")
                return True
        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            return False

    def get_session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Get async session factory"""
        if not self.async_session_factory:
            raise RuntimeError("Database not initialized. Call initialize() first.")
        return self.async_session_factory

    @asynccontextmanager
    async def get_session(self) -> AsyncGenerator[AsyncSession, None]:
        """Context manager for async database sessions"""
        if not self.async_session_factory:
            raise RuntimeError("Database not initialized. Call initialize() first.")

        async with self.async_session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()


# Global database manager instance
db = DatabaseManager()
