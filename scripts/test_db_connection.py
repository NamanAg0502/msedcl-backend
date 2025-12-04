#!/usr/bin/env python3
"""Test database connection"""

import asyncio
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.core.config import settings
from src.core.database import db


async def test_connection():
    """Test database connection"""
    print("Testing database connection...")
    print(f"Database URL: {settings.DATABASE_URL.split('@')[0]}@... (hidden)")

    try:
        await db.initialize()
        print("✓ Database engine initialized")

        is_healthy = await db.health_check()
        if is_healthy:
            print("✓ Database connection successful!")
            return True
        else:
            print("✗ Database health check failed")
            return False
    except Exception as e:
        print(f"✗ Database connection failed: {e}")
        print("\nTroubleshooting:")
        print("1. Check DATABASE_URL in .env file")
        print("2. Verify password is correct and URL-encoded if needed")
        print("3. Check Supabase database is running")
        print("4. Verify network/firewall allows connection")
        return False
    finally:
        await db.close()


if __name__ == "__main__":
    success = asyncio.run(test_connection())
    sys.exit(0 if success else 1)
