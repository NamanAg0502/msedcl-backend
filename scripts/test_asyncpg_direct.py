#!/usr/bin/env python3
"""Direct asyncpg connection test to isolate the issue"""

import asyncio
import sys
from pathlib import Path
from urllib.parse import urlparse

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.config import settings
import asyncpg


async def test_direct_asyncpg():
    """Test direct asyncpg connection with various SSL configurations"""
    print("Testing direct asyncpg connection...")

    if not settings.DATABASE_URL:
        print("✗ DATABASE_URL not set")
        return False

    # Parse the URL
    url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    parsed = urlparse(url)

    host = parsed.hostname
    port = parsed.port or 5432
    user = parsed.username
    password = parsed.password
    database = parsed.path.lstrip("/")

    print(f"Connecting to: {user}@{host}:{port}/{database}")

    # Test 1: No SSL
    print("\n--- Test 1: No SSL ---")
    try:
        conn = await asyncio.wait_for(
            asyncpg.connect(
                host=host,
                port=port,
                user=user,
                password=password,
                database=database,
                ssl=None,
                timeout=10,
            ),
            timeout=15,
        )
        await conn.close()
        print("✓ Connection successful WITHOUT SSL")
        return True
    except Exception as e:
        print(f"✗ Failed: {e}")

    # Test 2: SSL = True (require)
    print("\n--- Test 2: SSL = True (require) ---")
    try:
        conn = await asyncio.wait_for(
            asyncpg.connect(
                host=host,
                port=port,
                user=user,
                password=password,
                database=database,
                ssl=True,  # Require SSL
                timeout=10,
            ),
            timeout=15,
        )
        await conn.close()
        print("✓ Connection successful WITH SSL=True")
        return True
    except Exception as e:
        print(f"✗ Failed: {e}")

    # Test 3: SSL context
    print("\n--- Test 3: SSL Context ---")
    try:
        import ssl

        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE

        conn = await asyncio.wait_for(
            asyncpg.connect(
                host=host,
                port=port,
                user=user,
                password=password,
                database=database,
                ssl=ssl_context,
                timeout=10,
            ),
            timeout=15,
        )
        await conn.close()
        print("✓ Connection successful WITH SSL Context")
        return True
    except Exception as e:
        print(f"✗ Failed: {e}")

    # Test 4: Try with different timeout
    print("\n--- Test 4: Longer timeout (30s) ---")
    try:
        conn = await asyncio.wait_for(
            asyncpg.connect(
                host=host,
                port=port,
                user=user,
                password=password,
                database=database,
                ssl=True,
                timeout=30,  # Longer timeout
            ),
            timeout=35,
        )
        await conn.close()
        print("✓ Connection successful with longer timeout")
        return True
    except Exception as e:
        print(f"✗ Failed: {e}")

    print("\n✗ All connection attempts failed")
    return False


if __name__ == "__main__":
    success = asyncio.run(test_direct_asyncpg())
    sys.exit(0 if success else 1)
