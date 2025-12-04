"""Utilities for Alembic migrations"""

from typing import Type
from enum import Enum as PyEnum
from sqlalchemy.dialects.postgresql import ENUM
from alembic import op
import sqlalchemy as sa


def create_enum_type(enum_class: Type[PyEnum], enum_name: str) -> None:
    """Create a PostgreSQL ENUM type from a Python Enum class.

    Args:
        enum_class: Python Enum class (e.g., ConsumerStatus)
        enum_name: Name for the PostgreSQL ENUM type (e.g., 'consumer_status_enum')
    """
    # Extract enum values from the Python Enum class
    enum_values = [e.value for e in enum_class]

    # Create the PostgreSQL ENUM type using raw SQL for better control
    # This ensures the type is created before any tables reference it
    values_str = ", ".join(f"'{v}'" for v in enum_values)
    op.execute(f"CREATE TYPE {enum_name} AS ENUM ({values_str})")


def drop_enum_type(enum_name: str) -> None:
    """Drop a PostgreSQL ENUM type.

    Args:
        enum_name: Name of the PostgreSQL ENUM type to drop
    """
    op.execute(f"DROP TYPE IF EXISTS {enum_name} CASCADE")
