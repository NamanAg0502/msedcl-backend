#!/usr/bin/env python3
"""Helper script to switch DATABASE_URL to use Supabase Connection Pooler"""

import os
import re
from pathlib import Path


def switch_to_pooler():
    """Switch DATABASE_URL from direct connection (5432) to pooler (6543)"""
    env_file = Path(".env")

    if not env_file.exists():
        print("✗ .env file not found")
        return False

    # Read current .env
    with open(env_file, "r") as f:
        content = f.read()

    # Check if already using pooler
    if ":6543" in content:
        print("✓ Already using Connection Pooler (port 6543)")
        return True

    # Replace port 5432 with 6543
    if ":5432" in content:
        new_content = content.replace(":5432", ":6543")

        # Write back
        with open(env_file, "w") as f:
            f.write(new_content)

        print("✓ Switched to Connection Pooler (port 6543)")
        print("  Updated DATABASE_URL in .env file")
        print("\nNote: Connection Pooler is more reliable for external connections")
        return True
    else:
        print("✗ Could not find port 5432 in DATABASE_URL")
        print("  Current DATABASE_URL format:")
        # Show DATABASE_URL line without password
        for line in content.split("\n"):
            if "DATABASE_URL" in line and "postgresql" in line:
                # Hide password
                safe_line = re.sub(r":([^:@]+)@", ":****@", line)
                print(f"  {safe_line}")
        return False


if __name__ == "__main__":
    switch_to_pooler()
