#!/usr/bin/env python3
"""Test Supabase connection using asyncpg (matches the psycopg2 pattern)"""

import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.config import settings
import asyncpg


async def test_connection():
    """Test database connection using asyncpg directly"""
    print("Testing Supabase connection with asyncpg...")

    # Parse DATABASE_URL
    if not settings.DATABASE_URL:
        print("✗ DATABASE_URL is not set in .env file")
        return False

    # Extract connection details from URL
    # Format: postgresql+asyncpg://user:password@host:port/dbname
    url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "").replace(
        "postgresql://", ""
    )

    if "@" not in url:
        print("✗ Invalid DATABASE_URL format")
        return False

    # Parse URL
    auth_part, rest = url.split("@", 1)
    if ":" in auth_part:
        user, password = auth_part.split(":", 1)
    else:
        user = auth_part
        password = ""

    if "/" in rest:
        host_port, dbname = rest.split("/", 1)
        # Remove query parameters if any
        dbname = dbname.split("?")[0]
    else:
        host_port = rest
        dbname = "postgres"

    if ":" in host_port:
        host, port = host_port.split(":")
        port = int(port)
    else:
        host = host_port
        port = 5432

    print(f"Connecting to: {user}@{host}:{port}/{dbname}")

    # Configure SSL for Supabase (equivalent to sslmode=require)
    ssl_config = True if "supabase.co" in host or "supabase" in host.lower() else None

    try:
        conn = await asyncpg.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=dbname,
            ssl=ssl_config,  # True = require SSL (equivalent to sslmode=require)
            timeout=30,
        )

        # Test query
        result = await conn.fetchval("SELECT 1")
        await conn.close()

        if result == 1:
            print("✓ Connection successful!")
            print("✓ SSL is properly configured")
            return True
        else:
            print("✗ Connection test failed")
            return False

    except asyncio.TimeoutError:
        print("✗ Connection timeout")
        print("\nTroubleshooting:")
        print("1. Check if Supabase database is running")
        print("2. Verify firewall/network allows connection")
        print(
            "3. Try using Connection Pooler (port 6543) instead of direct (port 5432)"
        )
        return False
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        print("\nTroubleshooting:")
        print("1. Verify credentials are correct")
        print("2. Check DATABASE_URL format in .env")
        print("3. Ensure SSL is required (should be automatic for Supabase)")
        return False


if __name__ == "__main__":
    success = asyncio.run(test_connection())
    sys.exit(0 if success else 1)
