"""Consumer model"""

from datetime import datetime
from sqlalchemy import (
    Column,
    String,
    DateTime,
    Integer,
    Boolean,
    Date,
    Text,
    TypeDecorator,
)
from sqlalchemy.dialects.postgresql import UUID, ENUM, TIMESTAMP, JSONB
from sqlalchemy.sql import func
import uuid

from src.db.base import Base
from src.core.config import settings
from src.models.enums import ConsumerStatus


class SafeEnum(TypeDecorator):
    """Custom enum that safely handles corrupted database values.

    Uses PostgreSQL ENUM as the base type for proper database compatibility,
    while providing safe fallback handling for corrupted values when reading
    and ensuring lowercase conversion for consistency.
    """

    # Class-level impl placeholder - will be set per instance
    impl = String
    cache_ok = True

    def __init__(self, enum_class, name=None, *args, **kwargs):
        """Initialize SafeEnum with enum class.

        Args:
            enum_class: The enum class (e.g., ConsumerStatus)
            name: PostgreSQL enum type name (e.g., 'consumer_status_enum')
            *args: Additional arguments passed to ENUM
            **kwargs: Additional keyword arguments passed to ENUM
        """
        self.enum_class = enum_class
        # Generate enum name if not provided
        if name is None:
            name = f"{enum_class.__name__.lower()}_enum"

        # Store the enum type name and create ENUM instance
        # Pass enum values explicitly to ensure lowercase values are used
        self.enum_type_name = name
        enum_values = [e.value for e in enum_class]  # Get lowercase values
        self._enum_impl = ENUM(
            *enum_values, name=name, create_type=False, *args, **kwargs
        )

        # Initialize TypeDecorator with String as placeholder
        super().__init__()

    def load_dialect_impl(self, dialect):
        """Load the dialect-specific implementation.

        Return the ENUM type so SQLAlchemy uses it for PostgreSQL casting.
        This is the key - it tells SQLAlchemy the actual database type is ENUM.
        """
        return self._enum_impl

    def process_bind_param(self, value, dialect):
        """Convert Python enum to database value.

        Converts enum instances to their string values (lowercase).
        The underlying ENUM type will handle PostgreSQL casting.

        Args:
            value: Python enum instance or string
            dialect: SQLAlchemy dialect

        Returns:
            String value (lowercase) - ENUM type handles PostgreSQL casting
        """
        if value is None:
            return None
        # Convert enum instance to its string value (must be lowercase)
        if isinstance(value, self.enum_class):
            # Return the lowercase value (not the enum name)
            return (
                value.value.lower()
                if hasattr(value.value, "lower")
                else str(value.value).lower()
            )
        # For strings, ensure lowercase
        if isinstance(value, str):
            return value.lower()
        return str(value).lower()

    def bind_processor(self, dialect):
        """Return a bind processor that ensures lowercase conversion.

        This ensures our process_bind_param is called before the ENUM type
        processes the value.
        """

        def process(value):
            # Convert to lowercase first
            converted = self.process_bind_param(value, dialect)
            # Return the converted value - ENUM type will handle casting
            return converted

        return process

    def process_result_value(self, value, dialect):
        """Convert database value to Python enum with safe fallback.

        Args:
            value: Database value (enum or string)
            dialect: SQLAlchemy dialect

        Returns:
            Python enum instance, or fallback to PENDING if invalid
        """
        if value is None:
            return None
        # Strip quotes if they exist (database corruption fix)
        cleaned_value = value.strip("'\"") if isinstance(value, str) else value
        try:
            return self.enum_class(cleaned_value)
        except (ValueError, KeyError):
            # Fallback to PENDING if value is invalid (handles corrupted data)
            return ConsumerStatus.PENDING


class Consumer(Base):
    """MSEDCL Consumer model"""

    __tablename__ = "consumers"
    __table_args__ = (
        {"schema": settings.DATABASE_SCHEMA}
        if settings.DATABASE_SCHEMA != "public"
        else None
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default="gen_random_uuid()",
    )
    msedcl_consumer_id = Column(String(50), unique=True, nullable=False, index=True)
    login_name = Column(String(100), nullable=False, unique=True, index=True)
    password_encrypted = Column(Text, nullable=False)
    email_assigned = Column(String(255), nullable=False, unique=True, index=True)
    mobile_number = Column(
        String(20), nullable=True, comment="Mobile number for consumer account"
    )

    # Status and tracking
    # Use SafeEnum with String base - handles lowercase conversion
    # The database column is ENUM type, so values are cast automatically
    status = Column(
        SafeEnum(ConsumerStatus, name="consumer_status_enum"),
        nullable=False,
        default="pending",  # Use lowercase string directly
    )
    last_bill_date = Column(Date, nullable=True)
    last_sync_at = Column(TIMESTAMP(timezone=True), nullable=True)
    failure_reason = Column(Text, nullable=True)

    created_at = Column(
        TIMESTAMP(timezone=True), nullable=False, server_default="now()"
    )
    updated_at = Column(
        TIMESTAMP(timezone=True), nullable=False, server_default="now()"
    )

    def __repr__(self) -> str:
        return f"<Consumer {self.msedcl_consumer_id}>"
