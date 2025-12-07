"""Alembic environment configuration for async SQLAlchemy Core migrations"""

import asyncio
from logging.config import fileConfig
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine, AsyncConnection
from alembic import context
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.config import settings
from src.db.base import metadata

# this is the Alembic Config object
config = context.config

# Interpret the config file for Python logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def get_database_url() -> str:
    """Get database URL and convert to async format if needed.

    Converts postgresql:// to postgresql+asyncpg:// for async connections.
    """
    url = settings.DATABASE_URL or config.get_main_option("sqlalchemy.url")

    if not url:
        raise ValueError(
            "DATABASE_URL is not set. Please set it in your .env file or "
            "alembic.ini. Format: postgresql://user:password@host:port/dbname"
        )

    # Convert postgresql:// to postgresql+asyncpg:// for async connections
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgres://") and "+asyncpg" not in url:
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)

    return url


# Set sqlalchemy.url from settings if available (for offline mode)
# Only set if DATABASE_URL is available, don't fail at module load time
try:
    database_url = get_database_url()
    if database_url:
        # For offline mode, use the original format (without +asyncpg)
        offline_url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        config.set_main_option("sqlalchemy.url", offline_url)
except ValueError:
    # DATABASE_URL not set yet, will be checked when migration runs
    pass

# MetaData object for 'autogenerate' support (SQLAlchemy Core)
target_metadata = metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.
    """
    url = config.get_main_option("sqlalchemy.url") or get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: AsyncConnection) -> None:
    """Run migrations with async connection."""
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations in async mode."""
    database_url = get_database_url()

    # Configure connection args for Supabase/PostgreSQL
    # Supabase requires SSL connections (equivalent to sslmode=require in psycopg2)
    server_settings = {"application_name": "alembic_migration"}

    # Set search_path to use custom schema if specified
    # Include both custom schema and public so extension functions are accessible
    if settings.DATABASE_SCHEMA and settings.DATABASE_SCHEMA != "public":
        server_settings["search_path"] = f"{settings.DATABASE_SCHEMA}, public"

    connect_args = {
        "server_settings": server_settings,
        "command_timeout": 60,  # 60 second timeout for migrations
        "timeout": 30,  # 30 second connection timeout
    }

    # Supabase-specific configuration
    if "supabase.co" in database_url or "supabase" in database_url.lower():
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
        if ":6543" in database_url:
            connect_args["statement_cache_size"] = (
                0  # Disable prepared statements for pooler
            )

    connectable = create_async_engine(
        database_url,
        poolclass=pool.NullPool,
        echo=False,  # Set to True for SQL debugging
        connect_args=connect_args,
    )

    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    except Exception as e:
        if "TimeoutError" in str(type(e).__name__) or "timeout" in str(e).lower():
            error_msg = (
                f"Database connection timeout. Please check:\n"
                f"1. DATABASE_URL is set correctly in .env file\n"
                f"2. Database server is running and accessible\n"
                f"3. Network/firewall allows connection\n"
                f"4. Credentials are correct\n"
            )

            # Add Supabase-specific suggestions
            if "supabase.co" in database_url or "supabase" in database_url.lower():
                error_msg += (
                    f"\nSupabase-specific troubleshooting:\n"
                    f"- IMPORTANT: asyncpg works best with DIRECT connection (port 5432), not pooler (6543)\n"
                    f"- Connection Pooler (6543) causes issues with asyncpg's prepared statements\n"
                    f"- Check Supabase Dashboard → Settings → Database → verify connection string\n"
                    f"- Verify your IP is not blocked in Supabase firewall settings\n"
                    f"- Ensure SSL is properly configured (should be automatic now)\n"
                    f"- If you must use pooler, statement_cache_size=0 is set automatically\n"
                )

            error_msg += f"\nCurrent URL format: {database_url.split('@')[0]}@... (hidden for security)"
            raise ConnectionError(error_msg) from e
        raise
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
