"""CSV Export Service for parsed bill data.

Provides functionality to export parsed bill data to CSV format
with support for filtering by consumer, date range, etc.

The export uses the actual BillParsedData model columns to ensure
all extracted fields are properly exported to CSV.
"""

import csv
import io
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.inspection import inspect

from src.repositories.parsed_data_repository import ParsedDataRepository
from src.models.parsed_data import BillParsedData


class CSVColumnConfig:
    """Configuration for CSV column ordering and display names."""

    # Columns to exclude from CSV export (internal/system columns)
    EXCLUDED_COLUMNS = frozenset({'id', 'created_at', 'updated_at'})

    # Priority columns that should appear first in the CSV
    PRIORITY_COLUMNS = (
        'bill_id',
        'validation_status',
        'parsed_at',
        'consumer_no',
        'consumer_name',
        'address',
        'bill_date',
        'due_date',
        'bill_month_of',
        'tariff',
        'category',
    )

    # Mapping from database column names to Excel specification header names
    # Based on docs/extracted_filed_vertical.xlsx (217 fields)
    DISPLAY_NAME_OVERRIDES: Dict[str, str] = {
        # Consumer Details (1-29)
        'consumer_name': 'Consumer Name',
        'consumer_no': 'Consumer No',
        'address': 'Address',
        'village': 'Village',
        'pincode': 'Pincode',
        'email_id': 'Email ID',
        'mobile_no': 'Mobile No.',
        'activity': 'Activity',
        'meter_no': 'Meter No.',
        'sanctioned_load_kw': 'Sanctioned load (KW)',
        'connected_load_kw': 'Connected Load (KW)',
        'contract_demand_kva': 'Contract Demand (KVA)',
        'con_demand_40_percent': '40% of Con. Demand(KVA)',
        'con_demand_50_percent': '50% of Con. Demand(KVA)',
        'con_demand_60_percent': '60% of Con. Demand(KVA)',
        'tariff': 'Tariff',
        'seasonal': 'Seasonal',
        'urban_rural_flag': 'Urban/Rural Flag',
        'express_feeder_flag': 'Express Feeder Flag',
        'feeder_voltage_kv': 'Feeder Voltage (KV)',
        'dtc': 'DTC',
        'pc_mr_route_seq': 'PC-MR-ROUTE-SEQ',
        'bu': 'BU',
        'pc': 'PC',
        'date_of_connection': 'Date of Connection',
        'category': 'Category',
        'gstin': 'GSTIN',
        'supply_at': 'Supply at',
        'elec_duty': 'Elec.Duty',
        'pan': 'PAN',

        # Previous Month & Security Deposit (30-35)
        'prev_highest_month': 'Prev. Highest (Mth)',
        'prev_highest_bill_demand_kva': 'Prev. Highest Bill Demand (KVA)',
        'security_deposit_held': 'Security Deposit Held Rs.',
        'bank_guarantee': 'Bank Guarantee Rs.:',
        'addl_sd_demanded': 'Addl. S.D. Demanded Rs.',
        'sd_arrears': 'S.D. Arrears Rs.',

        # Bill Location Info (36-39)
        'bill_month_of': 'BILL OF SUPPLY FOR THE MONTH OF',
        'circle': 'Circle',
        'division': 'Division',
        'sub_division': 'Sub Division',

        # TOD Zone 1: 22:00-06:00 (Night) (40-43)
        'tod_zone1_rate': 'TOD Zone - 2200 Hrs-0600 Hrs - Rate',
        'tod_zone1_units': 'TOD Zone - 2200 Hrs-0600 Hrs - Units',
        'tod_zone1_demand': 'TOD Zone - 2200 Hrs-0600 Hrs - Demand',
        'tod_zone1_charges': 'TOD Zone - 2200 Hrs-0600 Hrs - Charges Rs.',

        # TOD Zone 2: 06:00-09:00 & 12:00-18:00 (44-47)
        'tod_zone2_rate': 'TOD Zone - 0600 Hrs-0900 Hrs & 1200 Hrs-1800 Hrs - Rate',
        'tod_zone2_units': 'TOD Zone - 0600 Hrs-0900 Hrs & 1200 Hrs-1800 Hrs - Units',
        'tod_zone2_demand': 'TOD Zone - 0600 Hrs-0900 Hrs & 1200 Hrs-1800 Hrs - Demand',
        'tod_zone2_charges': 'TOD Zone - 0600 Hrs-0900 Hrs & 1200 Hrs-1800 Hrs - Charges Rs.',

        # TOD Zone 3: 09:00-12:00 (48-51)
        'tod_zone3_rate': 'TOD Zone - 0900 Hrs - 1200 Hrs - Rate',
        'tod_zone3_units': 'TOD Zone - 0900 Hrs - 1200 Hrs - Units',
        'tod_zone3_demand': 'TOD Zone - 0900 Hrs - 1200 Hrs - Demand',
        'tod_zone3_charges': 'TOD Zone - 0900 Hrs - 1200 Hrs - Charges Rs.',

        # TOD Zone 4: 18:00-22:00 (Peak) (52-55)
        'tod_zone4_rate': 'TOD Zone - 1800 Hrs-2200 Hrs - Rate',
        'tod_zone4_units': 'TOD Zone - 1800 Hrs-2200 Hrs - Units',
        'tod_zone4_demand': 'TOD Zone - 1800 Hrs-2200 Hrs - Demand',
        'tod_zone4_charges': 'TOD Zone - 1800 Hrs-2200 Hrs - Charges Rs.',

        # Reading Details - Current (56-62)
        'reading_date_current': 'Reading Date Current',
        'reading_current_kwh': 'Reading Current - KWH',
        'reading_current_kvah': 'Reading Current - KVAH',
        'reading_current_rkvah_lag': 'Reading Current - RKVAH (LAG)',
        'reading_current_rkvah_lead': 'Reading Curren - RKVAH (LEAD)',
        'reading_current_kw_md': 'Reading Current - KW (MD)',
        'reading_current_kva_md': 'Reading Current - KVA (MD)',

        # Reading Details - Previous (63-69)
        'reading_date_previous': 'Reading Date Previous',
        'reading_previous_kwh': 'Reading Previous - KWH',
        'reading_previous_kvah': 'Reading Previous - KVAH',
        'reading_previous_rkvah_lag': 'Reading Previous - RKVAH (LAG)',
        'reading_previous_rkvah_lead': 'Reading Previous - RKVAH (LEAD)',
        'reading_previous_kw_md': 'Reading Previous - KW (MD)',
        'reading_previous_kva_md': 'Reading Previous - KVA (MD)',

        # Difference (70-75)
        'difference_kwh': 'Difference - KWH',
        'difference_kvah': 'Difference - KVAH',
        'difference_rkvah_lag': 'Difference - RKVAH (LAG)',
        'difference_rkvah_lead': 'Difference - RKVAH (LEAD)',
        'difference_kw_md': 'Difference - KW (MD)',
        'difference_kva_md': 'Difference - KVA (MD)',

        # Multiplying Factor (76-81)
        'mf_kwh': 'Multiplying Factor - KWH',
        'mf_kvah': 'Multiplying Factor - KVAH',
        'mf_rkvah_lag': 'Multiplying Factor - RKVAH (LAG)',
        'mf_rkvah_lead': 'Multiplying Factor - RKVAH (LEAD)',
        'mf_kw_md': 'Multiplying Factor - KW (MD)',
        'mf_kva_md': 'Multiplying Factor - KVA (MD)',

        # Consumption (82-87)
        'consumption_kwh': 'Consumption - KWH',
        'consumption_kvah': 'Consumption - KVAH',
        'consumption_rkvah_lag': 'Consumption - RKVAH (LAG)',
        'consumption_rkvah_lead': 'Consumption - RKVAH (LEAD)',
        'consumption_kw_md': 'Consumption - KW (MD)',
        'consumption_kva_md': 'Consumption - KVA (MD)',

        # LT Metering (88-93)
        'lt_metering_kwh': 'LT Metering - KWH',
        'lt_metering_kvah': 'LT Metering - KVAH',
        'lt_metering_rkvah_lag': 'LT Metering - RKVAH (LAG)',
        'lt_metering_rkvah_lead': 'LT Metering - RKVAH (LEAD)',
        'lt_metering_kw_md': 'LT Metering - KW (MD)',
        'lt_metering_kva_md': 'LT Metering - KVA (MD)',

        # Adjustment (94-99)
        'adjustment_kwh': 'Adjustment - KWH',
        'adjustment_kvah': 'Adjustment - KVAH',
        'adjustment_rkvah_lag': 'Adjustment - RKVAH (LAG)',
        'adjustment_rkvah_lead': 'Adjustment - RKVAH (LEAD)',
        'adjustment_kw_md': 'Adjustment - KW (MD)',
        'adjustment_kva_md': 'Adjustment - KVA (MD)',

        # Assessed Consumption (100-105)
        'assessed_consump_kwh': 'Assessed Consump - KWH',
        'assessed_consump_kvah': 'Assessed Consump - KVAH',
        'assessed_consump_rkvah_lag': 'Assessed Consump - RKVAH (LAG)',
        'assessed_consump_rkvah_lead': 'Assessed Consump - RKVAH (LEAD)',
        'assessed_consump_kw_md': 'Assessed Consump - KW (MD)',
        'assessed_consump_kva_md': 'Assessed Consump - KVA (MD)',

        # Total Consumption (106-111)
        'total_consumption_kwh': 'Total Consumption - KWH',
        'total_consumption_kvah': 'Total Consumption - KVAH',
        'total_consumption_rkvah_lag': 'Total Consumption - RKVAH (LAG)',
        'total_consumption_rkvah_lead': 'Total Consumption - RKVAH (LEAD)',
        'total_consumption_kw_md': 'Total Consumption - KW (MD)',
        'total_consumption_kva_md': 'Total Consumption - KVA (MD)',

        # Billing Details (112-117)
        'billed_demand_kva': 'Billed Demand KVA',
        'billed_demand_rate': 'Billed Demand KVA @ Rs.',
        'assessed_pf': 'Assessed P.F.',
        'avg_pf': 'Avg. P.F.',
        'billed_pf': 'Billed P.F.',
        'load_factor': 'L.F.',

        # Electricity Duty (118-126)
        'ed_industrial_base': 'Industrial - ED on(Rs.)',
        'ed_industrial_rate': 'Industrial - Rate %',
        'ed_industrial_amount': 'Industrial - Amount Rs.',
        'ed_residential_base': 'Residential - ED on(Rs.)',
        'ed_residential_rate': 'Residential - Rate %',
        'ed_residential_amount': 'Residential - Amount Rs.',
        'ed_commercial_base': 'Commercial - ED on(Rs.)',
        'ed_commercial_rate': 'Commercial - Rate %',
        'ed_commercial_amount': 'Commercial - Amount Rs.',

        # Energy Charges by Consumption Type (127-135)
        'ec_industrial_units': 'Consumption Type - Industrial - Units',
        'ec_industrial_rate': 'Consumption Type - Industrial - Rate',
        'ec_industrial_charges': 'Consumption Type - Industrial - Charges Rs.',
        'ec_residential_units': 'Consumption Type - Residential - Units',
        'ec_residential_rate': 'Consumption Type - Residential - Rate',
        'ec_residential_charges': 'Consumption Type - Residential - Charges Rs.',
        'ec_commercial_units': 'Consumption Type - Commercial - Units',
        'ec_commercial_rate': 'Consumption Type - Commercial - Rate',
        'ec_commercial_charges': 'Consumption Type - Commercial - Charges Rs.',

        # Charges Summary (136-148)
        'demand_charges': 'Demand Charges',
        'wheeling_charges': 'Wheeling Charges',
        'energy_charges': 'Energy Charges',
        'tod_tariff_ec': 'TOD Tariff EC',
        'fac': 'FAC',
        'electricity_duty': 'Electricity Duty',
        'other_charges': 'Other charges',
        'tax_on_sale': 'Tax on Sale',
        'pf_penal_charges': 'P.F. Penal Charges/P.F. Inc.',
        'charges_excess_demand': 'Charges for Excess Demand',
        'nddf_benefits': 'NDDF BENEFITS',
        'debit_bill_adjustment': 'Debit Bill Adjustment',
        'total_current_bill': 'TOTAL CURRENT BILL',

        # Arrears & Totals (149-156)
        'current_interest': 'Current Interest',
        'principal_arrears': 'Principle Arrears',
        'interest_arrears': 'Interest Arrears',
        'total_bill_rounded': 'Total Bill (Rounded) Rs.',
        'delayed_payment_charges': 'Delayed Payment Charges Rs.',
        'amount_payable_after_date': 'Amount Payable After',
        'amount_payable_after_amount': 'Amount Payable After -------- AMOUNT',
        'amount_in_words': 'Amount in Words',

        # Solar Tariff - Slot A: 00:00-06:00 & 22:00-24:00 (157-165)
        'solar_slot_a_import_current': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - IMPORT - CURRENT READING',
        'solar_slot_a_import_previous': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - IMPORT - PREVIOUS READING',
        'solar_slot_a_import_units': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - IMPORT - Units',
        'solar_slot_a_export_current': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - EXPORT - CURRENT READING',
        'solar_slot_a_export_previous': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - EXPORT - PREVIOUS READING',
        'solar_slot_a_export_units': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - EXPORT - Units',
        'solar_slot_a_gen_current': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - GENERATION - CURRENT READING',
        'solar_slot_a_gen_previous': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - GENERATION - PREVIOUS READING',
        'solar_slot_a_gen_units': 'Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - GENERATION - Units',

        # Solar Tariff - Slot B: 06:00-09:00 & 12:00-18:00 (166-174)
        'solar_slot_b_import_current': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - IMPORT - CURRENT READING',
        'solar_slot_b_import_previous': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - IMPORT - PREVIOUS READING',
        'solar_slot_b_import_units': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - IMPORT - Units',
        'solar_slot_b_export_current': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - EXPORT - CURRENT READING',
        'solar_slot_b_export_previous': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - EXPORT - PREVIOUS READING',
        'solar_slot_b_export_units': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - EXPORT - Units',
        'solar_slot_b_gen_current': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - GENERATION - CURRENT READING',
        'solar_slot_b_gen_previous': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - GENERATION - PREVIOUS READING',
        'solar_slot_b_gen_units': 'Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - GENERATION - Units',

        # Solar Tariff - Slot C: 09:00-12:00 (175-183)
        'solar_slot_c_import_current': 'Solar Tariff - 0900 Hrs - 1200 Hrs - IMPORT - CURRENT READING',
        'solar_slot_c_import_previous': 'Solar Tariff - 0900 Hrs - 1200 Hrs - IMPORT - PREVIOUS READING',
        'solar_slot_c_import_units': 'Solar Tariff - 0900 Hrs - 1200 Hrs - IMPORT - Units',
        'solar_slot_c_export_current': 'Solar Tariff - 0900 Hrs - 1200 Hrs - EXPORT - CURRENT READING',
        'solar_slot_c_export_previous': 'Solar Tariff - 0900 Hrs - 1200 Hrs - EXPORT - PREVIOUS READING',
        'solar_slot_c_export_units': 'Solar Tariff - 0900 Hrs - 1200 Hrs - EXPORT - Units',
        'solar_slot_c_gen_current': 'Solar Tariff - 0900 Hrs - 1200 Hrs - GENERATION - CURRENT READING',
        'solar_slot_c_gen_previous': 'Solar Tariff - 0900 Hrs - 1200 Hrs - GENERATION - PREVIOUS READING',
        'solar_slot_c_gen_units': 'Solar Tariff - 0900 Hrs - 1200 Hrs - GENERATION - Units',

        # Solar Tariff - Slot D: 18:00-22:00 (184-192)
        'solar_slot_d_import_current': 'Solar Tariff - 1800 Hrs -2200 Hrs - IMPORT - CURRENT READING',
        'solar_slot_d_import_previous': 'Solar Tariff - 1800 Hrs -2200 Hrs - IMPORT - PREVIOUS READING',
        'solar_slot_d_import_units': 'Solar Tariff - 1800 Hrs -2200 Hrs - IMPORT - Units',
        'solar_slot_d_export_current': 'Solar Tariff - 1800 Hrs -2200 Hrs - EXPORT - CURRENT READING',
        'solar_slot_d_export_previous': 'Solar Tariff - 1800 Hrs -2200 Hrs - EXPORT - PREVIOUS READING',
        'solar_slot_d_export_units': 'Solar Tariff - 1800 Hrs -2200 Hrs - EXPORT - Units',
        'solar_slot_d_gen_current': 'Solar Tariff - 1800 Hrs -2200 Hrs - GENERATION - CURRENT READING',
        'solar_slot_d_gen_previous': 'Solar Tariff - 1800 Hrs -2200 Hrs - GENERATION - PREVIOUS READING',
        'solar_slot_d_gen_units': 'Solar Tariff - 1800 Hrs -2200 Hrs - GENERATION - Units',

        # Solar Tariff - Total (193-201)
        'solar_total_import_current': 'Solar Tariff - TOTAL - IMPORT - CURRENT READING',
        'solar_total_import_previous': 'Solar Tariff - TOTAL - IMPORT - PREVIOUS READING',
        'solar_total_import_units': 'Solar Tariff - TOTAL - IMPORT - Units',
        'solar_total_export_current': 'Solar Tariff - TOTAL - EXPORT - CURRENT READING',
        'solar_total_export_previous': 'Solar Tariff - TOTAL - EXPORT - PREVIOUS READING',
        'solar_total_export_units': 'Solar Tariff - TOTAL - EXPORT - Units',
        'solar_total_gen_current': 'Solar Tariff - TOTAL - GENERATION - CURRENT READING',
        'solar_total_gen_previous': 'Solar Tariff - TOTAL - GENERATION - PREVIOUS READING',
        'solar_total_gen_units': 'Solar Tariff - TOTAL - GENERATION - Units',

        # Banking & Billing (202-206)
        'offset_units': 'Offset',
        'previous_banked': 'Prvious Banked',
        'current_banked': 'Current Banked',
        'banking_charge_unit': 'Banking Charge Unit',
        'billed_units': 'Billed',

        # Bill Dates & Amounts (207-214)
        'bill_date': 'BILL DATE',
        'due_date': 'DUE DATE',
        'if_paid_upto': 'IF PAID UPTO',
        'if_paid_after': 'IF PAID AFTER',
        'bill_date_amount': 'BILL DATE -------- AMOUNT',
        'due_date_amount': 'DUE DATE -------- AMOUNT',
        'if_paid_upto_amount': 'IF PAID UPTO -------- AMOUNT',
        'if_paid_after_amount': 'IF PAID AFTER -------- AMOUNT',

        # Payment History & Message (215-217)
        'last_receipt_no_date': 'Last Receipt No./Date',
        'last_month_payment': 'Last Month Payment',
        'message': 'Message',

        # Incentives, Rebates & Subsidies
        'prompt_payment_discount': 'Prompt Payment Discount',
        'load_factor_incentive': 'Load Factor Incentive',
        'incremental_consumption_rebate': 'Incremental Consumption Rebate',
        'bulk_consumption_rebate': 'Bulk Consumption Rebate',
        'tax_collection_at_source': 'Tax Collection at Source (TCS)',
        'region_subsidy': 'Region Subsidy',
        'textile_subsidy': 'Textile Subsidy',
        'govt_subsidy': 'Govt. Subsidy',

        # Rate fields
        'wheeling_rate': 'Wheeling Rate (Rs/Unit)',
        'fac_rate': 'FAC Rate (Ps/Unit)',
        'tax_rate': 'Tax Rate (Ps/Unit)',

        # Solar Meter Numbers
        'solar_export_meter_no': 'Solar Export Meter No.',
        'solar_gen_meter_no': 'Solar Generation Meter No.',

        # System/Internal fields (not in Excel spec but in DB)
        'bill_id': 'Bill ID',
        'validation_status': 'Validation Status',
        'validation_issues': 'Validation Issues',
        'parser_used': 'Parser Used',
        'parsed_at': 'Parsed At',
    }

    @classmethod
    def get_ordered_columns(cls) -> List[str]:
        """Get all model columns in proper order for CSV export.

        Returns:
            List of column names with priority columns first,
            followed by remaining columns in model definition order.
        """
        # Get all columns from the model
        all_columns = [
            col.name for col in BillParsedData.__table__.columns
            if col.name not in cls.EXCLUDED_COLUMNS
        ]

        # Build ordered list: priority columns first, then rest
        ordered = []
        remaining = set(all_columns)

        # Add priority columns that exist in model
        for col in cls.PRIORITY_COLUMNS:
            if col in remaining:
                ordered.append(col)
                remaining.remove(col)

        # Add remaining columns in model definition order
        for col in all_columns:
            if col in remaining:
                ordered.append(col)

        return ordered

    @classmethod
    def get_display_name(cls, column_name: str) -> str:
        """Convert column name to human-readable display name.

        Args:
            column_name: Database column name (snake_case)

        Returns:
            Human-readable display name
        """
        # Check for custom override
        if column_name in cls.DISPLAY_NAME_OVERRIDES:
            return cls.DISPLAY_NAME_OVERRIDES[column_name]

        # Convert snake_case to Title Case
        return column_name.replace('_', ' ').title()

    @classmethod
    def get_headers(cls) -> List[str]:
        """Get CSV header row with display names.

        Returns:
            List of display names for all columns
        """
        return [cls.get_display_name(col) for col in cls.get_ordered_columns()]


class CSVExportService:
    """Service for exporting parsed bill data to CSV.

    Exports all fields from the BillParsedData model to CSV format.
    Empty fields are included as blank values to maintain consistent
    column structure across all exports.
    """

    def __init__(self, db: AsyncSession):
        """Initialize CSV export service.

        Args:
            db: Database session
        """
        self.db = db
        self.parsed_data_repo = ParsedDataRepository(db)
        self.log = structlog.get_logger(__name__)
        self._columns = CSVColumnConfig.get_ordered_columns()
        self._headers = CSVColumnConfig.get_headers()

    async def export_bills_csv(
        self,
        consumer_no: Optional[str] = None,
        from_date: Optional[datetime] = None,
        to_date: Optional[datetime] = None,
        limit: int = 10000,
    ) -> str:
        """Export parsed bill data to CSV string.

        Args:
            consumer_no: Filter by consumer number
            from_date: Filter by bill date >= from_date
            to_date: Filter by bill date <= to_date
            limit: Maximum records to export

        Returns:
            CSV string with all parsed bill data fields
        """
        self.log.info(
            "Exporting bills to CSV",
            consumer_no=consumer_no,
            from_date=str(from_date) if from_date else None,
            to_date=str(to_date) if to_date else None,
            limit=limit,
        )

        # Fetch parsed data
        parsed_records = await self.parsed_data_repo.get_all_for_export(
            consumer_no=consumer_no,
            from_date=from_date,
            to_date=to_date,
            limit=limit,
        )

        self.log.info(
            "Found records for export",
            record_count=len(parsed_records),
            column_count=len(self._columns),
        )

        # Generate CSV
        return self._generate_csv(parsed_records)

    async def export_consumer_bills_csv(
        self,
        consumer_no: str,
        limit: int = 100,
    ) -> str:
        """Export all bills for a specific consumer to CSV.

        Args:
            consumer_no: Consumer number
            limit: Maximum records

        Returns:
            CSV string with consumer's parsed bill data
        """
        parsed_records = await self.parsed_data_repo.get_by_consumer_no(
            consumer_no=consumer_no,
            limit=limit,
        )

        self.log.info(
            "Exporting consumer bills to CSV",
            consumer_no=consumer_no,
            record_count=len(parsed_records),
        )

        return self._generate_csv(parsed_records)

    def _generate_csv(self, records: Sequence[BillParsedData]) -> str:
        """Generate CSV string from parsed data records.

        Args:
            records: Sequence of BillParsedData records

        Returns:
            CSV string with headers and all field values
        """
        output = io.StringIO()
        writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)

        # Write header row
        writer.writerow(self._headers)

        # Write data rows
        for record in records:
            row = self._record_to_row(record)
            writer.writerow(row)

        return output.getvalue()

    def _record_to_row(self, record: BillParsedData) -> List[str]:
        """Convert a BillParsedData record to CSV row.

        Args:
            record: BillParsedData model instance

        Returns:
            List of string values for all columns
        """
        row = []
        for column_name in self._columns:
            value = getattr(record, column_name, None)
            row.append(self._format_value(value))
        return row

    def _format_value(self, value: Any) -> str:
        """Format a value for CSV output.

        Handles various data types appropriately:
        - None -> empty string
        - datetime -> ISO format
        - date -> YYYY-MM-DD
        - Decimal -> string representation
        - UUID -> string representation
        - Other -> str()

        Args:
            value: Any value from the model

        Returns:
            String representation for CSV
        """
        if value is None:
            return ""
        if isinstance(value, datetime):
            return value.strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(value, date):
            return value.strftime("%Y-%m-%d")
        if isinstance(value, Decimal):
            # Remove trailing zeros for cleaner output
            return str(value.normalize()) if value == value.to_integral_value() else str(value)
        if isinstance(value, UUID):
            return str(value)
        return str(value)

    async def get_export_stats(
        self,
        consumer_no: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get statistics about available export data.

        Args:
            consumer_no: Optional filter by consumer

        Returns:
            Dictionary with export statistics
        """
        # Get counts by validation status
        valid_count = len(
            await self.parsed_data_repo.get_by_validation_status("valid", limit=10000)
        )
        warning_count = len(
            await self.parsed_data_repo.get_by_validation_status("warnings", limit=10000)
        )
        error_count = len(
            await self.parsed_data_repo.get_by_validation_status("errors", limit=10000)
        )

        return {
            "total_records": valid_count + warning_count + error_count,
            "valid_records": valid_count,
            "warning_records": warning_count,
            "error_records": error_count,
            "fields_per_record": len(self._columns),
            "column_names": self._columns,
        }

    def get_column_count(self) -> int:
        """Get the number of columns in the CSV export.

        Returns:
            Number of columns exported (excluding internal fields)
        """
        return len(self._columns)
