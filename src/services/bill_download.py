"""Bill download service for downloading and storing bills"""

from datetime import datetime, timedelta, date
from typing import Optional, List, Tuple, Dict
from uuid import UUID

import structlog
from sqlalchemy import select, insert, and_
from sqlalchemy.ext.asyncio import AsyncSession

from src.automation.browser import PageHelper
from src.automation.templates.msedcl import MSEDCLTemplate
from src.core.logging import get_logger
from src.models.tables import bills, consumers
from src.storage.supabase_client import SupabaseStorageClient
from src.utils.date_parser import parse_bill_date, parse_bill_amount
from src.utils.bill_parser import BillParser
from src.utils.exceptions import BrowserAutomationException

logger = get_logger(__name__)


class BillDownloadService:
    """Service for downloading and managing bills"""

    def __init__(
        self,
        db: AsyncSession,
        storage_client: SupabaseStorageClient,
    ):
        """Initialize bill download service.

        Args:
            db: Database session
            storage_client: Supabase storage client
        """
        self.db = db
        self.storage_client = storage_client
        self.log = structlog.get_logger(__name__)

    async def download_all_bills(
        self,
        consumer_id: UUID,
        template: MSEDCLTemplate,
        delay_between_downloads_ms: int = 500,
    ) -> Tuple[int, int, List[UUID]]:
        """Download all available bills for a consumer.

        Workflow:
        1. Navigate to bills page
        2. Extract bill list
        3. For each bill:
           - Check if already downloaded
           - Download HTML
           - Upload to Supabase
           - Create bill record in DB

        Args:
            consumer_id: Consumer UUID
            template: MSEDCLTemplate instance with active page
            delay_between_downloads_ms: Delay between downloads to avoid rate limiting (default 500ms)

        Returns:
            Tuple of (success_count, failed_count, list_of_bill_ids)

        Raises:
            BrowserAutomationException: If navigation or extraction fails
        """
        self.log.info("Starting bulk bill download", consumer_id=str(consumer_id))

        success_count = 0
        failed_count = 0
        bill_ids = []

        try:
            # Navigate to bills page
            await template.navigate_to_bills()

            # Get available bills
            bill_list = await template.get_available_bills()

            if not bill_list:
                self.log.warning("No bills found for consumer", consumer_id=str(consumer_id))
                return (0, 0, [])

            self.log.info(
                f"Found {len(bill_list)} bills to download",
                consumer_id=str(consumer_id),
            )

            # Download each bill
            for bill_info in bill_list:
                try:
                    bill_id = await self._download_and_save_bill(
                        consumer_id=consumer_id,
                        bill_info=bill_info,
                        template=template,
                    )

                    if bill_id:
                        success_count += 1
                        bill_ids.append(bill_id)
                        self.log.info(
                            "Bill downloaded successfully",
                            consumer_id=str(consumer_id),
                            bill_id=str(bill_id),
                        )
                    else:
                        failed_count += 1

                except Exception as e:
                    failed_count += 1
                    self.log.error(
                        "Failed to download bill",
                        consumer_id=str(consumer_id),
                        bill_info=bill_info,
                        error=str(e),
                        exc_info=True,
                    )
                    continue

                # Delay between downloads to avoid rate limiting
                await template.page.page.wait_for_timeout(delay_between_downloads_ms)

            # Update consumer last_bill_date if we downloaded any bills
            if bill_ids:
                await self._update_consumer_last_bill_date(consumer_id)

            self.log.info(
                "Bulk bill download completed",
                consumer_id=str(consumer_id),
                success_count=success_count,
                failed_count=failed_count,
            )

            return (success_count, failed_count, bill_ids)

        except Exception as e:
            self.log.error(
                "Bulk bill download failed",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def download_latest_bill(
        self,
        consumer_id: UUID,
        template: MSEDCLTemplate,
        delay_between_downloads_ms: int = 500,
    ) -> Tuple[bool, Optional[UUID]]:
        """Download latest bill for a consumer (incremental sync).

        Workflow:
        1. Get consumer's last_bill_date from DB
        2. Calculate expected next bill date (last_bill_date + 37 days)
        3. Check if it's time for new bill
        4. Navigate to bills page
        5. Extract first bill from list
        6. If bill is newer than last_bill_date, download it

        Args:
            consumer_id: Consumer UUID
            template: MSEDCLTemplate instance with active page
            delay_between_downloads_ms: Delay between downloads to avoid rate limiting (default 500ms)

        Returns:
            Tuple of (downloaded, bill_id_or_none)

        Raises:
            BrowserAutomationException: If navigation or extraction fails
        """
        self.log.info("Starting incremental bill download", consumer_id=str(consumer_id))

        try:
            # Get consumer's last bill date
            stmt = select(consumers.c.last_bill_date).where(
                consumers.c.id == consumer_id
            )
            result = await self.db.execute(stmt)
            row = result.fetchone()

            if not row or not row[0]:
                self.log.info(
                    "No previous bill date found, downloading first bill",
                    consumer_id=str(consumer_id),
                )
                # No previous bills, download the latest one
                return await self._download_first_available_bill(consumer_id, template)

            last_bill_date = row[0]

            # Calculate expected next bill date
            expected_date = last_bill_date + timedelta(days=37)
            today = date.today()

            if today < expected_date:
                self.log.info(
                    "Too early for new bill",
                    consumer_id=str(consumer_id),
                    last_bill_date=str(last_bill_date),
                    expected_date=str(expected_date),
                    days_until=str((expected_date - today).days),
                )
                return (False, None)

            # Navigate to bills page
            await template.navigate_to_bills()

            # Get available bills
            bill_list = await template.get_available_bills()

            if not bill_list:
                self.log.warning("No bills found for consumer", consumer_id=str(consumer_id))
                return (False, None)

            # Check if first bill is newer than last_bill_date
            first_bill = bill_list[0]
            first_bill_date = parse_bill_date(first_bill.get("bill_date", ""))

            if not first_bill_date:
                self.log.warning(
                    "Could not parse first bill date",
                    consumer_id=str(consumer_id),
                    bill_date=first_bill.get("bill_date"),
                )
                return (False, None)

            if first_bill_date <= last_bill_date:
                self.log.info(
                    "No new bill available",
                    consumer_id=str(consumer_id),
                    last_bill_date=str(last_bill_date),
                    first_bill_date=str(first_bill_date),
                )
                # Update last_sync_at even if no new bill
                await self._update_consumer_last_sync(consumer_id)
                return (False, None)

            # Download the new bill
            self.log.info(
                "New bill found, downloading",
                consumer_id=str(consumer_id),
                new_bill_date=str(first_bill_date),
            )

            bill_id = await self._download_and_save_bill(
                consumer_id=consumer_id,
                bill_info=first_bill,
                template=template,
            )

            if bill_id:
                # Update consumer last_bill_date and last_sync_at
                await self._update_consumer_last_bill_date(consumer_id)
                self.log.info(
                    "Latest bill downloaded successfully",
                    consumer_id=str(consumer_id),
                    bill_id=str(bill_id),
                )
                return (True, bill_id)
            else:
                return (False, None)

        except Exception as e:
            self.log.error(
                "Incremental bill download failed",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def _download_first_available_bill(
        self,
        consumer_id: UUID,
        template: MSEDCLTemplate,
    ) -> Tuple[bool, Optional[UUID]]:
        """Download first available bill (for consumers with no previous bills).

        Args:
            consumer_id: Consumer UUID
            template: MSEDCLTemplate instance

        Returns:
            Tuple of (downloaded, bill_id_or_none)
        """
        try:
            await template.navigate_to_bills()
            bill_list = await template.get_available_bills()

            if not bill_list:
                return (False, None)

            first_bill = bill_list[0]
            bill_id = await self._download_and_save_bill(
                consumer_id=consumer_id,
                bill_info=first_bill,
                template=template,
            )

            if bill_id:
                await self._update_consumer_last_bill_date(consumer_id)
                return (True, bill_id)
            else:
                return (False, None)

        except Exception as e:
            self.log.error(
                "Failed to download first bill",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
            raise

    async def _download_and_save_bill(
        self,
        consumer_id: UUID,
        bill_info: Dict[str, str],
        template: MSEDCLTemplate,
    ) -> Optional[UUID]:
        """Download single bill and save to storage and database.

        Args:
            consumer_id: Consumer UUID
            bill_info: Bill information dictionary
            template: MSEDCLTemplate instance

        Returns:
            Bill UUID if successful, None otherwise
        """
        try:
            # Parse bill data
            bill_date_str = bill_info.get("bill_date", "")
            bill_amount_str = bill_info.get("bill_amount", "")
            due_date_str = bill_info.get("due_date", "")

            bill_month = parse_bill_date(bill_date_str)
            if not bill_month:
                self.log.warning(
                    "Could not parse bill date, skipping",
                    bill_date=bill_date_str,
                )
                return None

            # Check if bill already exists
            stmt = select(bills.c.id).where(
                and_(
                    bills.c.consumer_id == consumer_id,
                    bills.c.bill_month == bill_month,
                )
            )
            result = await self.db.execute(stmt)
            existing_bill = result.fetchone()

            if existing_bill:
                self.log.info(
                    "Bill already exists, skipping download",
                    consumer_id=str(consumer_id),
                    bill_month=str(bill_month),
                )
                return existing_bill[0]

            # Download bill HTML
            html_content = await template.download_bill(bill_info)

            # Upload to Supabase
            storage_path = await self.storage_client.upload_bill_html(
                consumer_id=consumer_id,
                bill_month=bill_month,
                html_content=html_content,
            )

            # Parse detailed bill data from HTML
            parsed_bill = BillParser.parse_bill_html(html_content)

            # Use parsed data if available, fallback to table data
            bill_amount = parsed_bill.get("amount") if parsed_bill else None
            if not bill_amount:
                bill_amount = parse_bill_amount(bill_amount_str)

            due_date = parsed_bill.get("due_date") if parsed_bill else None
            if not due_date:
                due_date = parse_bill_date(due_date_str) if due_date_str else None

            # Use parsed bill number, fallback to bill_date_str
            bill_number = parsed_bill.get("bill_number") if parsed_bill else None
            if not bill_number:
                bill_number = bill_date_str

            # Build comprehensive metadata from parsed data
            metadata = {
                "original_bill_id": bill_info.get("bill_id"),
                "row_index": bill_info.get("row_index"),
                "extracted_at": datetime.utcnow().isoformat(),
            }

            # Add parsed bill data to metadata
            if parsed_bill:
                metadata.update({
                    "meter_details": parsed_bill.get("meter_details"),
                    "consumption": parsed_bill.get("consumption"),
                    "charges": parsed_bill.get("charges"),
                    "meter_number": parsed_bill.get("meter_number"),
                    "service_period": parsed_bill.get("service_period"),
                    "consumer_name": parsed_bill.get("consumer_name"),
                    "consumer_address": parsed_bill.get("consumer_address"),
                    "bill_number": parsed_bill.get("bill_number"),
                })

            # Create bill record in database
            insert_stmt = (
                insert(bills)
                .values(
                    consumer_id=consumer_id,
                    bill_month=bill_month,
                    bill_number=bill_number,
                    amount=bill_amount,
                    due_date=due_date,
                    storage_path=storage_path,
                    storage_url=None,  # Will be generated on demand
                    metadata=metadata,
                    downloaded_at=datetime.utcnow(),
                )
                .returning(bills.c.id)
            )

            result = await self.db.execute(insert_stmt)
            await self.db.commit()

            bill_id = result.scalar_one()

            self.log.info(
                "Bill saved to database",
                consumer_id=str(consumer_id),
                bill_id=str(bill_id),
                bill_month=str(bill_month),
                storage_path=storage_path,
            )

            return bill_id

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to download and save bill",
                consumer_id=str(consumer_id),
                bill_info=bill_info,
                error=str(e),
                exc_info=True,
            )
            return None

    async def _update_consumer_last_bill_date(self, consumer_id: UUID) -> None:
        """Update consumer's last_bill_date to the latest bill month.

        Args:
            consumer_id: Consumer UUID
        """
        try:
            # Get latest bill month for this consumer
            stmt = (
                select(bills.c.bill_month)
                .where(bills.c.consumer_id == consumer_id)
                .order_by(bills.c.bill_month.desc())
                .limit(1)
            )
            result = await self.db.execute(stmt)
            row = result.fetchone()

            if not row:
                return

            latest_bill_month = row[0]

            # Update consumer
            update_stmt = (
                consumers.update()
                .where(consumers.c.id == consumer_id)
                .values(
                    last_bill_date=latest_bill_month,
                    last_sync_at=datetime.utcnow(),
                )
            )
            await self.db.execute(update_stmt)
            await self.db.commit()

            self.log.info(
                "Consumer last_bill_date updated",
                consumer_id=str(consumer_id),
                last_bill_date=str(latest_bill_month),
            )

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to update consumer last_bill_date",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )

    async def _update_consumer_last_sync(self, consumer_id: UUID) -> None:
        """Update consumer's last_sync_at timestamp.

        Args:
            consumer_id: Consumer UUID
        """
        try:
            update_stmt = (
                consumers.update()
                .where(consumers.c.id == consumer_id)
                .values(last_sync_at=datetime.utcnow())
            )
            await self.db.execute(update_stmt)
            await self.db.commit()

            self.log.debug(
                "Consumer last_sync_at updated",
                consumer_id=str(consumer_id),
            )

        except Exception as e:
            await self.db.rollback()
            self.log.error(
                "Failed to update consumer last_sync_at",
                consumer_id=str(consumer_id),
                error=str(e),
                exc_info=True,
            )
