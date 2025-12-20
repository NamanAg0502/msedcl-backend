"""Excel exporter for MSEDCL bill data.

Exports extracted bill data to Excel format with each bill as a row
and fields as columns.
"""

from pathlib import Path
from typing import Any

import pandas as pd

# Define column order for Excel export (150 fields)
EXCEL_COLUMNS = [
    # Consumer Info
    "consumer_no",
    "consumer_name",
    "address",
    "village",
    "pincode",
    "email_id",
    "mobile_no",
    "activity",
    # Meter & Load
    "meter_no",
    "sanctioned_load_kw",
    "connected_load_kw",
    "contract_demand_kva",
    # Tariff & Connection
    "tariff",
    "category",
    "urban_rural_flag",
    "express_feeder_flag",
    "feeder_voltage_kv",
    "date_of_connection",
    "supply_at",
    "elec_duty",
    "gstin",
    "pan",
    # Historical
    "prev_highest_mth",
    "prev_highest_bill_demand_kva",
    # Security Deposit
    "security_deposit_held",
    "bank_guarantee",
    "addl_sd_demanded",
    "sd_arrears",
    # Bill Period & Location
    "bill_month",
    "circle",
    "division",
    "sub_division",
    # TOD Zone A (22:00-06:00)
    "tod_2200_0600_rate",
    "tod_2200_0600_units",
    "tod_2200_0600_charges",
    # TOD Zone B (06:00-09:00 & 12:00-18:00)
    "tod_0600_1800_rate",
    "tod_0600_1800_units",
    "tod_0600_1800_charges",
    # TOD Zone C (09:00-12:00)
    "tod_0900_1200_rate",
    "tod_0900_1200_units",
    "tod_0900_1200_charges",
    # TOD Zone D (18:00-22:00)
    "tod_1800_2200_rate",
    "tod_1800_2200_units",
    "tod_1800_2200_charges",
    # Current Readings
    "reading_date_current",
    "reading_current_kwh",
    "reading_current_rkvah_lag",
    "reading_current_rkvah_lead",
    "reading_current_kw_md",
    "reading_current_kva_md",
    # Previous Readings
    "reading_date_previous",
    "reading_previous_kwh",
    "reading_previous_rkvah_lag",
    "reading_previous_rkvah_lead",
    # Difference
    "difference_kwh",
    "difference_rkvah_lag",
    "difference_rkvah_lead",
    # Multiplying Factor
    "mf_kwh",
    "mf_rkvah_lag",
    "mf_rkvah_lead",
    "mf_kw_md",
    "mf_kva_md",
    # Consumption
    "consumption_kwh",
    "consumption_rkvah_lag",
    "consumption_rkvah_lead",
    "consumption_kw_md",
    "consumption_kva_md",
    # LT Metering
    "lt_metering_kwh",
    "lt_metering_rkvah_lag",
    "lt_metering_rkvah_lead",
    "lt_metering_kw_md",
    "lt_metering_kva_md",
    # Adjustment
    "adjustment_kwh",
    "adjustment_rkvah_lag",
    "adjustment_rkvah_lead",
    "adjustment_kw_md",
    "adjustment_kva_md",
    # Assessed Consumption
    "assessed_kwh",
    "assessed_rkvah_lag",
    "assessed_rkvah_lead",
    "assessed_kw_md",
    "assessed_kva_md",
    # Total Consumption
    "total_consumption_kwh",
    "total_consumption_kvah",
    "total_consumption_rkvah_lag",
    "total_consumption_rkvah_lead",
    "total_consumption_kw_md",
    "total_consumption_kva_md",
    # Billing
    "billed_demand_kva",
    "billed_demand_rate",
    "avg_pf",
    "billed_pf",
    "load_factor",
    # Charges
    "demand_charges",
    "wheeling_charges",
    "energy_charges",
    "tod_tariff_ec",
    "fac",
    "electricity_duty",
    "tax_on_sale",
    "excess_demand_charges",
    "debit_bill_adjustment",
    "total_current_bill",
    "delayed_payment_charges",
    "principle_arrears",
    "interest_arrears",
    "current_interest",
    "total_bill_rounded",
    # Energy Charges Breakdown - Industrial
    "industrial_units",
    "industrial_rate",
    "industrial_charges",
    # Energy Charges Breakdown - Residential
    "residential_units",
    "residential_rate",
    "residential_charges",
    # Energy Charges Breakdown - Commercial
    "commercial_units",
    "commercial_rate",
    "commercial_charges",
    # Electricity Duty Breakdown - Industrial
    "ed_industrial_base",
    "ed_industrial_rate",
    "ed_industrial_amount",
    # Electricity Duty Breakdown - Residential
    "ed_residential_base",
    "ed_residential_rate",
    "ed_residential_amount",
    # Electricity Duty Breakdown - Commercial
    "ed_commercial_base",
    "ed_commercial_rate",
    "ed_commercial_amount",
    # Dates
    "bill_date",
    "due_date",
    "if_paid_upto",
    "if_paid_after",
    # Amounts
    "bill_date_amount",
    "if_paid_upto_amount",
    "if_paid_after_amount",
    # Payment History
    "last_receipt_no_date",
    "last_month_payment",
    "amount_in_words",
    # Solar - Total
    "solar_total_import_units",
    "solar_total_export_units",
    "solar_total_export_current",
    "solar_total_export_previous",
    "solar_total_gen_current",
    "solar_total_gen_previous",
    "solar_total_gen_units",
    # Solar - Slot A (00:00-06:00)
    "solar_0000_0600_import_units",
    "solar_0000_0600_export_units",
    # Solar - Slot B (06:00-18:00)
    "solar_0600_1800_import_units",
    "solar_0600_1800_export_units",
    "solar_0600_1800_gen_units",
    # Solar - Slot C (09:00-12:00)
    "solar_0900_1200_import_units",
    "solar_0900_1200_export_units",
    "solar_0900_1200_gen_units",
    # Solar - Slot D (18:00-22:00)
    "solar_1800_2200_import_units",
    "solar_1800_2200_export_units",
    # Banking
    "offset",
    "previous_banked",
    "current_banked",
    "banking_charge_unit",
]


class ExcelExporter:
    """Export bill data to Excel format."""

    def __init__(self, columns: list[str] | None = None):
        """Initialize exporter with column order.

        Args:
            columns: Custom column order. Defaults to EXCEL_COLUMNS.
        """
        self.columns = columns or EXCEL_COLUMNS

    def export(
        self,
        bills: list[dict[str, Any]],
        output_path: str | Path,
        include_empty_columns: bool = True,
    ) -> Path:
        """Export bills to Excel file.

        Args:
            bills: List of bill dictionaries (one per PDF).
            output_path: Path to output Excel file.
            include_empty_columns: Include columns even if all values are empty.

        Returns:
            Path to created Excel file.
        """
        output_path = Path(output_path)

        # Create DataFrame with specified column order
        df = pd.DataFrame(bills)

        # Reorder columns, adding missing ones
        ordered_columns = []
        for col in self.columns:
            if col in df.columns or include_empty_columns:
                ordered_columns.append(col)

        # Add any extra columns not in predefined list
        extra_cols = [c for c in df.columns if c not in self.columns]
        ordered_columns.extend(extra_cols)

        # Reindex DataFrame with ordered columns
        df = df.reindex(columns=ordered_columns)

        # Export to Excel
        df.to_excel(output_path, index=False, sheet_name="Bills")

        return output_path

    def export_with_formatting(
        self,
        bills: list[dict[str, Any]],
        output_path: str | Path,
    ) -> Path:
        """Export bills to Excel with formatting (headers, column widths).

        Args:
            bills: List of bill dictionaries.
            output_path: Path to output Excel file.

        Returns:
            Path to created Excel file.
        """
        output_path = Path(output_path)

        # Create DataFrame
        df = pd.DataFrame(bills)
        df = df.reindex(columns=self.columns)

        # Write with xlsxwriter for formatting
        with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Bills")

            # Get worksheet
            worksheet = writer.sheets["Bills"]

            # Auto-adjust column widths
            for idx, col in enumerate(df.columns, 1):
                max_length = max(
                    len(str(col)),
                    df[col].astype(str).str.len().max() if not df[col].isna().all() else 0,
                )
                # Cap at 50 characters
                adjusted_width = min(max_length + 2, 50)
                worksheet.column_dimensions[chr(64 + idx) if idx <= 26 else f"{chr(64 + (idx - 1) // 26)}{chr(65 + (idx - 1) % 26)}"].width = adjusted_width

        return output_path

    def export_csv(
        self,
        bills: list[dict[str, Any]],
        output_path: str | Path,
        include_empty_columns: bool = False,
    ) -> Path:
        """Export bills to CSV file.

        Args:
            bills: List of bill dictionaries (one per PDF).
            output_path: Path to output CSV file.
            include_empty_columns: Include columns even if all values are empty.

        Returns:
            Path to created CSV file.
        """
        output_path = Path(output_path)

        # Create DataFrame with specified column order
        df = pd.DataFrame(bills)

        # Reorder columns, adding missing ones
        ordered_columns = []
        for col in self.columns:
            if col in df.columns or include_empty_columns:
                ordered_columns.append(col)

        # Add any extra columns not in predefined list
        extra_cols = [c for c in df.columns if c not in self.columns]
        ordered_columns.extend(extra_cols)

        # Reindex DataFrame with ordered columns
        df = df.reindex(columns=ordered_columns)

        # Remove empty columns if requested
        if not include_empty_columns:
            df = df.dropna(axis=1, how="all")

        # Export to CSV
        df.to_csv(output_path, index=False)

        return output_path
