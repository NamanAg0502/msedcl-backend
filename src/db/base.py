"""Database base metadata and legacy ORM setup"""

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)

# MetaData for SQLAlchemy Core tables
# Note: Schema is set per-table using __table_args__ to avoid conflicts
metadata = MetaData()

# Base model for legacy ORM models (for backward compatibility)
# Schema will be set on individual tables via __table_args__
Base = declarative_base(metadata=metadata)

# Engine and session factory (lazily initialized)
engine = None
async_session_maker = None


def init_db_engine():
    """Initialize async engine and session maker"""
    global engine, async_session_maker

    if settings.DATABASE_URL:
        # Set search_path to use custom schema if specified
        # Include both custom schema and public so extension functions are accessible
        server_settings = {"application_name": settings.APP_NAME}
        if settings.DATABASE_SCHEMA and settings.DATABASE_SCHEMA != "public":
            server_settings["search_path"] = f"{settings.DATABASE_SCHEMA}, public"
            logger.info(
                f"Database schema set to: {settings.DATABASE_SCHEMA} (with public for extensions)"
            )

        engine = create_async_engine(
            settings.DATABASE_URL,
            echo=settings.DATABASE_ECHO,
            pool_size=settings.DATABASE_POOL_SIZE,
            max_overflow=settings.DATABASE_MAX_OVERFLOW,
            pool_recycle=settings.DATABASE_POOL_RECYCLE,
            connect_args={"server_settings": server_settings},
        )

        async_session_maker = sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autocommit=False,
            autoflush=False,
        )
        logger.info("Database engine initialized")


async def get_db_session() -> AsyncSession:
    """Get database session for dependency injection"""
    if not async_session_maker:
        raise RuntimeError("Database not initialized. Call init_db_engine() first.")
    async with async_session_maker() as session:
        yield session
