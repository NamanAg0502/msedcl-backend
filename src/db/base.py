"""Database base metadata and legacy ORM setup"""

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from src.core.config import settings
from src.core.logging import get_logger

logger = get_logger(__name__)

# MetaData for SQLAlchemy Core tables
metadata = MetaData()

# Base model for legacy ORM models (for backward compatibility)
Base = declarative_base()

# Engine and session factory (lazily initialized)
engine = None
async_session_maker = None


def init_db_engine():
    """Initialize async engine and session maker"""
    global engine, async_session_maker

    if settings.DATABASE_URL:
        engine = create_async_engine(
            settings.DATABASE_URL,
            echo=settings.DATABASE_ECHO,
            pool_size=settings.DATABASE_POOL_SIZE,
            max_overflow=settings.DATABASE_MAX_OVERFLOW,
            pool_recycle=settings.DATABASE_POOL_RECYCLE,
            connect_args={"server_settings": {"application_name": settings.APP_NAME}},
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
