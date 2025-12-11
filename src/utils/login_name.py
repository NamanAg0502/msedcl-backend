"""Helper functions for generating login names"""

import random
import string
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from src.models.tables import consumers
from src.core.logging import get_logger

logger = get_logger(__name__)


async def generate_unique_login_name(
    db: AsyncSession,
    consumer_number: str,
    max_attempts: int = 10,
) -> str:
    """Generate a realistic and unique login name based on consumer number.

    The login name format will be: msedcl_{consumer_number}_{random_suffix}
    or if that's taken: msedcl_{consumer_number}_{longer_suffix}

    Args:
        db: Database session to check for uniqueness
        consumer_number: MSEDCL consumer number to base the login name on
        max_attempts: Maximum attempts to generate a unique name

    Returns:
        Unique login name string

    Raises:
        ValueError: If unable to generate unique login name after max_attempts
    """
    # Normalize consumer number (remove spaces, convert to lowercase)
    normalized_consumer = consumer_number.strip().upper().replace(" ", "")

    # Base login name format: msedcl_{consumer_number}
    base_name = f"msedcl_{normalized_consumer}"

    # Try base name first (no suffix)
    if await _is_login_name_available(db, base_name):
        logger.debug(f"Using base login name: '{base_name}'")
        return base_name

    # If base name is taken, add random suffix
    for attempt in range(1, max_attempts + 1):
        # Generate suffix: 4-6 random alphanumeric characters
        suffix_length = 4 if attempt <= 3 else 6
        suffix = "".join(
            random.choices(string.ascii_lowercase + string.digits, k=suffix_length)
        )

        login_name = f"{base_name}_{suffix}"

        if await _is_login_name_available(db, login_name):
            logger.debug(
                f"Generated unique login name with suffix: '{login_name}' (attempt {attempt}/{max_attempts})"
            )
            return login_name

    # If still not unique, use timestamp-based suffix
    import time

    timestamp_suffix = str(int(time.time()))[-6:]  # Last 6 digits of timestamp
    login_name = f"{base_name}_{timestamp_suffix}"

    if await _is_login_name_available(db, login_name):
        logger.debug(f"Using timestamp-based login name: '{login_name}'")
        return login_name

    # Final fallback: use UUID
    import uuid

    uuid_suffix = str(uuid.uuid4())[:8].replace("-", "")
    login_name = f"{base_name}_{uuid_suffix}"

    if await _is_login_name_available(db, login_name):
        logger.debug(f"Using UUID-based login name: '{login_name}'")
        return login_name

    raise ValueError(
        f"Unable to generate unique login name after {max_attempts} attempts"
    )


async def _is_login_name_available(
    db: AsyncSession,
    login_name: str,
) -> bool:
    """Check if a login name is available (not already in use).

    Args:
        db: Database session
        login_name: Login name to check

    Returns:
        True if login name is available, False otherwise
    """
    try:
        # Only select login_name to avoid column mismatch issues
        stmt = select(consumers.c.login_name).where(
            consumers.c.login_name == login_name
        )
        result = await db.execute(stmt)
        row = result.fetchone()
        return row is None
    except Exception as e:
        logger.error(
            f"Error checking login name availability for '{login_name}': {str(e)}"
        )
        # Rollback the transaction on error
        try:
            await db.rollback()
        except Exception:
            pass
        # On error, assume not available to be safe
        return False


def generate_default_password() -> str:
    """Generate a default password for new registrations.

    Returns:
        Default password string
    """
    # Default password: "Msedcl@123" - can be changed as needed
    return "Msedcl@123"


def generate_mobile_number() -> str:
    """Generate a mobile number for new registrations.

    Returns:
        Mobile number string (10 digits, starting with 6-9)
    """
    # Generate a valid Indian mobile number (10 digits, starting with 6-9)
    first_digit = random.choice(["6", "7", "8", "9"])
    remaining_digits = "".join([str(random.randint(0, 9)) for _ in range(9)])
    return f"{first_digit}{remaining_digits}"
