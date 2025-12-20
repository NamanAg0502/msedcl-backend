"""Helper functions for generating login names"""

import random
import string

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import get_logger
from src.models.tables import consumers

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


def generate_secure_password(length: int = 16) -> str:
    """Generate a secure random password for new registrations.

    Generates a cryptographically secure password that meets MSEDCL portal requirements:
    - At least one uppercase letter
    - At least one lowercase letter
    - At least one digit
    - At least one special character
    - Minimum length of 12 characters

    Args:
        length: Password length (minimum 12, default 16)

    Returns:
        Secure random password string
    """
    import secrets

    if length < 12:
        length = 12

    # Character sets
    uppercase = string.ascii_uppercase
    lowercase = string.ascii_lowercase
    digits = string.digits
    special = "@#$%&*!"  # MSEDCL-compatible special characters

    # Ensure at least one of each required character type
    password_chars = [
        secrets.choice(uppercase),
        secrets.choice(lowercase),
        secrets.choice(digits),
        secrets.choice(special),
    ]

    # Fill remaining length with random characters from all sets
    all_chars = uppercase + lowercase + digits + special
    password_chars.extend(secrets.choice(all_chars) for _ in range(length - 4))

    # Shuffle to avoid predictable positions
    random.shuffle(password_chars)

    return "".join(password_chars)


def generate_default_password() -> str:
    """Generate a secure password for new registrations.

    Returns:
        Secure random password string (16 characters)

    Note:
        This function now generates cryptographically secure passwords
        instead of using a hardcoded default.
    """
    return generate_secure_password(16)


def generate_mobile_number() -> str:
    """Generate a mobile number for new registrations.

    Returns:
        Mobile number string (10 digits)

    Note:
        Uses common Indian mobile prefixes (70xx-99xx series)
        which are more likely to pass portal validation.
    """
    # Use common mobile prefixes that are known to work
    # These are real operator prefixes in India (Jio, Airtel, Vi, BSNL)
    prefixes = [
        "70",
        "72",
        "73",
        "74",
        "75",
        "76",
        "77",
        "78",
        "79",  # Jio/others
        "80",
        "81",
        "82",
        "83",
        "84",
        "85",
        "86",
        "87",
        "88",
        "89",  # Various
        "90",
        "91",
        "92",
        "93",
        "94",
        "95",
        "96",
        "97",
        "98",
        "99",  # Airtel/Vi/BSNL
    ]
    prefix = random.choice(prefixes)
    remaining_digits = "".join([str(random.randint(0, 9)) for _ in range(8)])
    return f"{prefix}{remaining_digits}"
