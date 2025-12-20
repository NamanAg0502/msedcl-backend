#!/usr/bin/env python3
"""
MSEDCL Bill Demo Script

Directly invokes workflows (no HTTP API layer).

Usage:
    python demo/run_demo.py <consumer_number>
    python demo/run_demo.py <consumer_number> --sync   # Sync existing consumer

Example:
    python demo/run_demo.py 110019002850
"""

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path
from uuid import UUID

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.automation.browser import BrowserManager
from src.automation.captcha import CaptchaSolver
from src.automation.otp_service import OTPService
from src.core.config import settings
from src.core.database import DatabaseManager
from src.core.logging import get_logger
from src.models.enums import ConsumerStatus
from src.repositories.consumer_repository import ConsumerRepository
from src.services.csv_export import CSVExportService
from src.utils.login_name import generate_secure_password, generate_unique_login_name
from src.workflows.parsing import ParsingWorkflow
from src.workflows.registration import RegistrationWorkflow
from src.workflows.sync import SyncWorkflow

logger = get_logger(__name__)

# Output directories
DEMO_DIR = Path(__file__).parent
BILLS_DIR = DEMO_DIR / "bills"
CSV_DIR = DEMO_DIR / "csv"


def log(message: str, level: str = "INFO"):
    """Print timestamped log message."""
    timestamp = datetime.now().strftime("%H:%M:%S")
    prefix = {"INFO": "    ", "OK": "[OK]", "WAIT": "[..]", "ERR": "[!!]"}.get(
        level, "    "
    )
    print(f"[{timestamp}] {prefix} {message}")


async def run_registration(consumer_number: str) -> dict:
    """Run registration workflow for a new consumer.

    Args:
        consumer_number: 12-digit MSEDCL consumer number

    Returns:
        Workflow result dict
    """
    log(f"Starting registration for consumer: {consumer_number}")

    # Initialize components
    db_manager = DatabaseManager()
    await db_manager.initialize()

    browser_manager = BrowserManager(settings)
    await browser_manager.start()

    captcha_solver = CaptchaSolver(settings)
    await captcha_solver.initialize()

    otp_service = OTPService(settings)

    try:
        async with db_manager.get_session() as db:
            consumer_repo = ConsumerRepository(db)

            # Check if consumer already exists
            existing = await consumer_repo.get_by_consumer_number(consumer_number)
            if existing:
                log(f"Consumer already exists: {existing.id}", "INFO")
                log(f"Status: {existing.status}", "INFO")

                if existing.status == ConsumerStatus.ACTIVE:
                    log("Consumer is active, use --sync to download new bills", "INFO")
                    return {"success": False, "message": "Consumer already registered"}
                elif existing.status == ConsumerStatus.FAILED:
                    log("Consumer previously failed, retrying registration...", "WAIT")
                    consumer_id = existing.id
                else:
                    log(f"Consumer in {existing.status} state", "INFO")
                    return {
                        "success": False,
                        "message": f"Consumer in {existing.status} state",
                    }
            else:
                # Create new consumer
                log("Creating consumer record...")
                login_name = await generate_unique_login_name(db, consumer_number)
                password = generate_secure_password()
                from src.utils.login_name import generate_mobile_number

                mobile_number = generate_mobile_number()

                consumer = await consumer_repo.create(
                    {
                        "msedcl_consumer_id": consumer_number,
                        "login_name": login_name,
                        "password_encrypted": password,
                        "email_assigned": settings.GMAIL_ACCOUNT,
                        "mobile_number": mobile_number,
                        "status": ConsumerStatus.PENDING,
                    }
                )
                consumer_id = consumer.id
                log(f"Consumer created: {consumer_id}", "OK")

            # Run registration workflow
            workflow = RegistrationWorkflow(
                db=db,
                browser_manager=browser_manager,
                captcha_solver=captcha_solver,
                otp_service=otp_service,
            )

            log("Executing registration workflow...", "WAIT")
            result = await workflow.execute_with_consumer(consumer_id=consumer_id)

            if result.get("success"):
                log(f"Registration complete!", "OK")
                log(f"Bills downloaded: {result.get('bills_downloaded', 0)}", "OK")
            else:
                log(f"Registration failed: {result.get('message')}", "ERR")

            return result

    finally:
        await otp_service.disconnect()
        await browser_manager.stop()
        await db_manager.close()


async def run_sync(consumer_number: str) -> dict:
    """Run sync workflow for an existing consumer.

    Args:
        consumer_number: 12-digit MSEDCL consumer number

    Returns:
        Workflow result dict
    """
    log(f"Starting sync for consumer: {consumer_number}")

    # Initialize components
    db_manager = DatabaseManager()
    await db_manager.initialize()

    browser_manager = BrowserManager(settings)
    await browser_manager.start()

    captcha_solver = CaptchaSolver(settings)
    await captcha_solver.initialize()

    otp_service = OTPService(settings)

    try:
        async with db_manager.get_session() as db:
            consumer_repo = ConsumerRepository(db)

            # Find consumer
            consumer = await consumer_repo.get_by_consumer_number(consumer_number)
            if not consumer:
                log(f"Consumer not found: {consumer_number}", "ERR")
                return {"success": False, "message": "Consumer not found"}

            if consumer.status != ConsumerStatus.ACTIVE:
                log(f"Consumer not active (status: {consumer.status})", "ERR")
                return {
                    "success": False,
                    "message": f"Consumer not active: {consumer.status}",
                }

            log(f"Consumer found: {consumer.id}", "OK")
            log(f"Last bill date: {consumer.last_bill_date}", "INFO")

            # Run sync workflow
            workflow = SyncWorkflow(
                db=db,
                browser_manager=browser_manager,
                captcha_solver=captcha_solver,
                otp_service=otp_service,
            )

            log("Executing sync workflow...", "WAIT")
            result = await workflow.execute(consumer_id=consumer.id)

            if result.get("success"):
                if result.get("skipped"):
                    log(f"Sync skipped: {result.get('reason', 'Not due yet')}", "INFO")
                elif result.get("bill_downloaded"):
                    log("New bill downloaded!", "OK")
                else:
                    log("No new bill available", "INFO")
            else:
                log(f"Sync failed: {result.get('message')}", "ERR")

            return result

    finally:
        await otp_service.disconnect()
        await browser_manager.stop()
        await db_manager.close()


async def show_status(consumer_number: str) -> None:
    """Show consumer status and bills.

    Args:
        consumer_number: 12-digit MSEDCL consumer number
    """
    log(f"Fetching status for consumer: {consumer_number}")

    db_manager = DatabaseManager()
    await db_manager.initialize()

    try:
        async with db_manager.get_session() as db:
            consumer_repo = ConsumerRepository(db)
            from src.repositories.bill_repository import BillRepository

            bill_repo = BillRepository(db)

            consumer = await consumer_repo.get_by_consumer_number(consumer_number)
            if not consumer:
                log(f"Consumer not found: {consumer_number}", "ERR")
                return

            print("\n" + "=" * 50)
            print(f"  Consumer: {consumer_number}")
            print("=" * 50)
            print(f"  ID:            {consumer.id}")
            print(f"  Status:        {consumer.status}")
            print(f"  Login Name:    {consumer.login_name}")
            print(f"  Email:         {consumer.email_assigned}")
            print(f"  Last Bill:     {consumer.last_bill_date}")
            print(f"  Last Sync:     {consumer.last_sync_at}")
            print("=" * 50)

            # Get bills
            bills = await bill_repo.get_all_for_consumer(consumer.id)
            if bills:
                print(f"\n  Bills ({len(bills)}):")
                print("  " + "-" * 46)
                for bill in bills[:10]:  # Show latest 10
                    status = (
                        "parsed"
                        if bill.parsing_status == "completed"
                        else bill.parsing_status or "pending"
                    )
                    print(
                        f"  {bill.bill_date} | {status:10} | {bill.storage_path or 'no PDF'}"
                    )
                if len(bills) > 10:
                    print(f"  ... and {len(bills) - 10} more")
            else:
                print("\n  No bills found")

            print()

    finally:
        await db_manager.close()


def main():
    parser = argparse.ArgumentParser(
        description="MSEDCL Bill Demo - Direct Workflow Execution",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Register new consumer and download all bills
    python demo/run_demo.py 110019002850

    # Sync existing consumer (download new bill if available)
    python demo/run_demo.py 110019002850 --sync

    # Show consumer status and bills
    python demo/run_demo.py 110019002850 --status
        """,
    )
    parser.add_argument(
        "consumer_number",
        help="MSEDCL consumer number (12 digits)",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Run sync workflow instead of registration",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show consumer status and bills",
    )

    args = parser.parse_args()

    # Validate consumer number
    if len(args.consumer_number) != 12 or not args.consumer_number.isdigit():
        print(f"Error: Consumer number must be 12 digits, got: {args.consumer_number}")
        sys.exit(1)

    print("\n" + "=" * 50)
    print("  MSEDCL Bill Demo")
    print("=" * 50)
    print(f"  Consumer: {args.consumer_number}")
    print(
        f"  Mode:     {'Status' if args.status else 'Sync' if args.sync else 'Registration'}"
    )
    print("=" * 50 + "\n")

    try:
        if args.status:
            asyncio.run(show_status(args.consumer_number))
        elif args.sync:
            result = asyncio.run(run_sync(args.consumer_number))
            sys.exit(0 if result.get("success") else 1)
        else:
            result = asyncio.run(run_registration(args.consumer_number))
            sys.exit(0 if result.get("success") else 1)

    except KeyboardInterrupt:
        print("\n\nInterrupted by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n\nFailed: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
