"""add_bill_parsing_support

Revision ID: a1b2c3d4e5f6
Revises: 1493d6bac662
Create Date: 2025-01-13

Adds support for bill PDF parsing:
- Adds 'parsing' to job_type_enum
- Adds bill_id column to jobs table for parsing jobs
- Adds parsing_status column to bills table
- Creates bill_parsed_data table with 218 fields
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB, TIMESTAMP


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, None] = "003_seed_platform_data"
branch_labels: Union[Sequence[str], None] = None
depends_on: Union[Sequence[str], None] = None


def upgrade() -> None:
    # 1. Add 'parsing' to job_type_enum
    op.execute("ALTER TYPE job_type_enum ADD VALUE IF NOT EXISTS 'parsing'")

    # 2. Add bill_id column to jobs table (nullable for non-parsing jobs)
    op.add_column(
        "jobs",
        sa.Column("bill_id", UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_jobs_bill_id",
        "jobs",
        "bills",
        ["bill_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_jobs_bill_id", "jobs", ["bill_id"])

    # 3. Add parsing_status column to bills table
    op.add_column(
        "bills",
        sa.Column(
            "parsing_status",
            sa.String(20),
            nullable=False,
            server_default="pending",
        ),
    )
    op.create_index("ix_bills_parsing_status", "bills", ["parsing_status"])

    # 4. Create bill_parsed_data table with all 218 fields
    op.create_table(
        "bill_parsed_data",
        # Primary key
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "bill_id",
            UUID(as_uuid=True),
            sa.ForeignKey("bills.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        # Validation metadata
        sa.Column(
            "validation_status",
            sa.String(20),
            nullable=False,
            server_default="pending",
            comment="valid, warnings, errors",
        ),
        sa.Column(
            "validation_issues",
            JSONB,
            nullable=True,
            comment="Array of {field, message, severity}",
        ),
        sa.Column("parser_used", sa.String(50), nullable=True),
        sa.Column("parsed_at", TIMESTAMP(timezone=True), nullable=True),
        # =====================================================================
        # Consumer Details (Fields 0-29)
        # =====================================================================
        sa.Column("consumer_no", sa.String(50), nullable=True, comment="Field 0"),
        sa.Column("consumer_name", sa.String(255), nullable=True, comment="Field 1"),
        sa.Column("address", sa.Text, nullable=True, comment="Field 2"),
        sa.Column("village", sa.String(100), nullable=True, comment="Field 3"),
        sa.Column("pincode", sa.String(10), nullable=True, comment="Field 4"),
        sa.Column("email_id", sa.String(255), nullable=True, comment="Field 5"),
        sa.Column("mobile_no", sa.String(20), nullable=True, comment="Field 6"),
        sa.Column("activity", sa.String(100), nullable=True, comment="Field 7"),
        sa.Column("meter_no", sa.String(50), nullable=True, comment="Field 8"),
        sa.Column(
            "sanctioned_load_kw", sa.Numeric(12, 2), nullable=True, comment="Field 9"
        ),
        sa.Column(
            "connected_load_kw", sa.Numeric(12, 2), nullable=True, comment="Field 10"
        ),
        sa.Column(
            "contract_demand_kva", sa.Numeric(12, 2), nullable=True, comment="Field 11"
        ),
        sa.Column(
            "con_demand_40_percent",
            sa.Numeric(12, 2),
            nullable=True,
            comment="Field 12: 40% of Contract Demand",
        ),
        sa.Column(
            "con_demand_50_percent", sa.Numeric(12, 2), nullable=True, comment="Field 13"
        ),
        sa.Column(
            "con_demand_60_percent", sa.Numeric(12, 2), nullable=True, comment="Field 14"
        ),
        sa.Column("tariff", sa.String(50), nullable=True, comment="Field 15"),
        sa.Column("seasonal", sa.String(50), nullable=True, comment="Field 16"),
        sa.Column(
            "urban_rural_flag", sa.String(20), nullable=True, comment="Field 17"
        ),
        sa.Column(
            "express_feeder_flag", sa.String(10), nullable=True, comment="Field 18"
        ),
        sa.Column(
            "feeder_voltage_kv", sa.Numeric(10, 2), nullable=True, comment="Field 19"
        ),
        sa.Column("dtc", sa.String(50), nullable=True, comment="Field 20"),
        sa.Column("pc_mr_route_seq", sa.String(50), nullable=True, comment="Field 21"),
        sa.Column("bu", sa.String(50), nullable=True, comment="Field 22"),
        sa.Column("pc", sa.String(50), nullable=True, comment="Field 23"),
        sa.Column("date_of_connection", sa.Date, nullable=True, comment="Field 24"),
        sa.Column("category", sa.String(50), nullable=True, comment="Field 25"),
        sa.Column("gstin", sa.String(50), nullable=True, comment="Field 26"),
        sa.Column("supply_at", sa.String(100), nullable=True, comment="Field 27"),
        sa.Column("elec_duty", sa.String(50), nullable=True, comment="Field 28"),
        sa.Column("pan", sa.String(20), nullable=True, comment="Field 29"),
        # =====================================================================
        # Previous Highest & Security (Fields 30-35)
        # =====================================================================
        sa.Column(
            "prev_highest_month", sa.String(20), nullable=True, comment="Field 30"
        ),
        sa.Column(
            "prev_highest_bill_demand_kva",
            sa.Numeric(12, 2),
            nullable=True,
            comment="Field 31",
        ),
        sa.Column(
            "security_deposit_held", sa.Numeric(14, 2), nullable=True, comment="Field 32"
        ),
        sa.Column(
            "bank_guarantee", sa.Numeric(14, 2), nullable=True, comment="Field 33"
        ),
        sa.Column(
            "addl_sd_demanded", sa.Numeric(14, 2), nullable=True, comment="Field 34"
        ),
        sa.Column("sd_arrears", sa.Numeric(14, 2), nullable=True, comment="Field 35"),
        # =====================================================================
        # Bill Info & Location (Fields 36-39)
        # =====================================================================
        sa.Column(
            "bill_month_of",
            sa.String(50),
            nullable=True,
            comment="Field 36: BILL OF SUPPLY FOR THE MONTH OF",
        ),
        sa.Column("circle", sa.String(100), nullable=True, comment="Field 37"),
        sa.Column("division", sa.String(100), nullable=True, comment="Field 38"),
        sa.Column("sub_division", sa.String(100), nullable=True, comment="Field 39"),
        # =====================================================================
        # TOD Zone 1: 2200 Hrs-0600 Hrs (Fields 40-43)
        # =====================================================================
        sa.Column("tod_zone1_rate", sa.Numeric(10, 4), nullable=True, comment="Field 40"),
        sa.Column(
            "tod_zone1_units", sa.Numeric(14, 2), nullable=True, comment="Field 41"
        ),
        sa.Column(
            "tod_zone1_demand", sa.Numeric(12, 2), nullable=True, comment="Field 42"
        ),
        sa.Column(
            "tod_zone1_charges", sa.Numeric(14, 2), nullable=True, comment="Field 43"
        ),
        # =====================================================================
        # TOD Zone 2: 0600-0900 & 1200-1800 Hrs (Fields 44-47)
        # =====================================================================
        sa.Column("tod_zone2_rate", sa.Numeric(10, 4), nullable=True, comment="Field 44"),
        sa.Column(
            "tod_zone2_units", sa.Numeric(14, 2), nullable=True, comment="Field 45"
        ),
        sa.Column(
            "tod_zone2_demand", sa.Numeric(12, 2), nullable=True, comment="Field 46"
        ),
        sa.Column(
            "tod_zone2_charges", sa.Numeric(14, 2), nullable=True, comment="Field 47"
        ),
        # =====================================================================
        # TOD Zone 3: 0900-1200 Hrs (Fields 48-51)
        # =====================================================================
        sa.Column("tod_zone3_rate", sa.Numeric(10, 4), nullable=True, comment="Field 48"),
        sa.Column(
            "tod_zone3_units", sa.Numeric(14, 2), nullable=True, comment="Field 49"
        ),
        sa.Column(
            "tod_zone3_demand", sa.Numeric(12, 2), nullable=True, comment="Field 50"
        ),
        sa.Column(
            "tod_zone3_charges", sa.Numeric(14, 2), nullable=True, comment="Field 51"
        ),
        # =====================================================================
        # TOD Zone 4: 1800-2200 Hrs (Fields 52-55)
        # =====================================================================
        sa.Column("tod_zone4_rate", sa.Numeric(10, 4), nullable=True, comment="Field 52"),
        sa.Column(
            "tod_zone4_units", sa.Numeric(14, 2), nullable=True, comment="Field 53"
        ),
        sa.Column(
            "tod_zone4_demand", sa.Numeric(12, 2), nullable=True, comment="Field 54"
        ),
        sa.Column(
            "tod_zone4_charges", sa.Numeric(14, 2), nullable=True, comment="Field 55"
        ),
        # =====================================================================
        # Reading Details - Current (Fields 56-62)
        # =====================================================================
        sa.Column(
            "reading_date_current", sa.Date, nullable=True, comment="Field 56"
        ),
        sa.Column(
            "reading_current_kwh", sa.Numeric(14, 3), nullable=True, comment="Field 57"
        ),
        sa.Column(
            "reading_current_kvah", sa.Numeric(14, 3), nullable=True, comment="Field 58"
        ),
        sa.Column(
            "reading_current_rkvah_lag",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 59",
        ),
        sa.Column(
            "reading_current_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 60",
        ),
        sa.Column(
            "reading_current_kw_md", sa.Numeric(12, 3), nullable=True, comment="Field 61"
        ),
        sa.Column(
            "reading_current_kva_md",
            sa.Numeric(12, 3),
            nullable=True,
            comment="Field 62",
        ),
        # =====================================================================
        # Reading Details - Previous (Fields 63-69)
        # =====================================================================
        sa.Column(
            "reading_date_previous", sa.Date, nullable=True, comment="Field 63"
        ),
        sa.Column(
            "reading_previous_kwh", sa.Numeric(14, 3), nullable=True, comment="Field 64"
        ),
        sa.Column(
            "reading_previous_kvah",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 65",
        ),
        sa.Column(
            "reading_previous_rkvah_lag",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 66",
        ),
        sa.Column(
            "reading_previous_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 67",
        ),
        sa.Column(
            "reading_previous_kw_md",
            sa.Numeric(12, 3),
            nullable=True,
            comment="Field 68",
        ),
        sa.Column(
            "reading_previous_kva_md",
            sa.Numeric(12, 3),
            nullable=True,
            comment="Field 69",
        ),
        # =====================================================================
        # Difference (Fields 70-75)
        # =====================================================================
        sa.Column(
            "difference_kwh", sa.Numeric(14, 3), nullable=True, comment="Field 70"
        ),
        sa.Column(
            "difference_kvah", sa.Numeric(14, 3), nullable=True, comment="Field 71"
        ),
        sa.Column(
            "difference_rkvah_lag", sa.Numeric(14, 3), nullable=True, comment="Field 72"
        ),
        sa.Column(
            "difference_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 73",
        ),
        sa.Column(
            "difference_kw_md", sa.Numeric(12, 3), nullable=True, comment="Field 74"
        ),
        sa.Column(
            "difference_kva_md", sa.Numeric(12, 3), nullable=True, comment="Field 75"
        ),
        # =====================================================================
        # Multiplying Factor (Fields 76-81)
        # =====================================================================
        sa.Column("mf_kwh", sa.Numeric(10, 3), nullable=True, comment="Field 76"),
        sa.Column("mf_kvah", sa.Numeric(10, 3), nullable=True, comment="Field 77"),
        sa.Column("mf_rkvah_lag", sa.Numeric(10, 3), nullable=True, comment="Field 78"),
        sa.Column("mf_rkvah_lead", sa.Numeric(10, 3), nullable=True, comment="Field 79"),
        sa.Column("mf_kw_md", sa.Numeric(10, 3), nullable=True, comment="Field 80"),
        sa.Column("mf_kva_md", sa.Numeric(10, 3), nullable=True, comment="Field 81"),
        # =====================================================================
        # Consumption (Fields 82-87)
        # =====================================================================
        sa.Column(
            "consumption_kwh", sa.Numeric(14, 3), nullable=True, comment="Field 82"
        ),
        sa.Column(
            "consumption_kvah", sa.Numeric(14, 3), nullable=True, comment="Field 83"
        ),
        sa.Column(
            "consumption_rkvah_lag",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 84",
        ),
        sa.Column(
            "consumption_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 85",
        ),
        sa.Column(
            "consumption_kw_md", sa.Numeric(12, 3), nullable=True, comment="Field 86"
        ),
        sa.Column(
            "consumption_kva_md", sa.Numeric(12, 3), nullable=True, comment="Field 87"
        ),
        # =====================================================================
        # LT Metering (Fields 88-93)
        # =====================================================================
        sa.Column(
            "lt_metering_kwh", sa.Numeric(14, 3), nullable=True, comment="Field 88"
        ),
        sa.Column(
            "lt_metering_kvah", sa.Numeric(14, 3), nullable=True, comment="Field 89"
        ),
        sa.Column(
            "lt_metering_rkvah_lag",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 90",
        ),
        sa.Column(
            "lt_metering_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 91",
        ),
        sa.Column(
            "lt_metering_kw_md", sa.Numeric(12, 3), nullable=True, comment="Field 92"
        ),
        sa.Column(
            "lt_metering_kva_md", sa.Numeric(12, 3), nullable=True, comment="Field 93"
        ),
        # =====================================================================
        # Adjustment (Fields 94-99)
        # =====================================================================
        sa.Column(
            "adjustment_kwh", sa.Numeric(14, 3), nullable=True, comment="Field 94"
        ),
        sa.Column(
            "adjustment_kvah", sa.Numeric(14, 3), nullable=True, comment="Field 95"
        ),
        sa.Column(
            "adjustment_rkvah_lag",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 96",
        ),
        sa.Column(
            "adjustment_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 97",
        ),
        sa.Column(
            "adjustment_kw_md", sa.Numeric(12, 3), nullable=True, comment="Field 98"
        ),
        sa.Column(
            "adjustment_kva_md", sa.Numeric(12, 3), nullable=True, comment="Field 99"
        ),
        # =====================================================================
        # Assessed Consumption (Fields 100-105)
        # =====================================================================
        sa.Column(
            "assessed_consump_kwh",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 100",
        ),
        sa.Column(
            "assessed_consump_kvah",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 101",
        ),
        sa.Column(
            "assessed_consump_rkvah_lag",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 102",
        ),
        sa.Column(
            "assessed_consump_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 103",
        ),
        sa.Column(
            "assessed_consump_kw_md",
            sa.Numeric(12, 3),
            nullable=True,
            comment="Field 104",
        ),
        sa.Column(
            "assessed_consump_kva_md",
            sa.Numeric(12, 3),
            nullable=True,
            comment="Field 105",
        ),
        # =====================================================================
        # Total Consumption (Fields 106-111)
        # =====================================================================
        sa.Column(
            "total_consumption_kwh",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 106",
        ),
        sa.Column(
            "total_consumption_kvah",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 107",
        ),
        sa.Column(
            "total_consumption_rkvah_lag",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 108",
        ),
        sa.Column(
            "total_consumption_rkvah_lead",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 109",
        ),
        sa.Column(
            "total_consumption_kw_md",
            sa.Numeric(12, 3),
            nullable=True,
            comment="Field 110",
        ),
        sa.Column(
            "total_consumption_kva_md",
            sa.Numeric(12, 3),
            nullable=True,
            comment="Field 111",
        ),
        # =====================================================================
        # Billing Demand & Power Factor (Fields 112-117)
        # =====================================================================
        sa.Column(
            "billed_demand_kva", sa.Numeric(12, 2), nullable=True, comment="Field 112"
        ),
        sa.Column(
            "billed_demand_rate", sa.Numeric(12, 2), nullable=True, comment="Field 113"
        ),
        sa.Column(
            "assessed_pf", sa.Numeric(6, 4), nullable=True, comment="Field 114"
        ),
        sa.Column("avg_pf", sa.Numeric(6, 4), nullable=True, comment="Field 115"),
        sa.Column("billed_pf", sa.Numeric(6, 4), nullable=True, comment="Field 116"),
        sa.Column(
            "load_factor", sa.Numeric(6, 2), nullable=True, comment="Field 117: L.F."
        ),
        # =====================================================================
        # Electricity Duty - Industrial (Fields 118-120)
        # =====================================================================
        sa.Column(
            "ed_industrial_base",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 118: Industrial ED on(Rs.)",
        ),
        sa.Column(
            "ed_industrial_rate",
            sa.Numeric(6, 2),
            nullable=True,
            comment="Field 119: Industrial Rate %",
        ),
        sa.Column(
            "ed_industrial_amount",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 120: Industrial Amount Rs.",
        ),
        # =====================================================================
        # Electricity Duty - Residential (Fields 121-123)
        # =====================================================================
        sa.Column(
            "ed_residential_base",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 121",
        ),
        sa.Column(
            "ed_residential_rate", sa.Numeric(6, 2), nullable=True, comment="Field 122"
        ),
        sa.Column(
            "ed_residential_amount",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 123",
        ),
        # =====================================================================
        # Electricity Duty - Commercial (Fields 124-126)
        # =====================================================================
        sa.Column(
            "ed_commercial_base", sa.Numeric(14, 2), nullable=True, comment="Field 124"
        ),
        sa.Column(
            "ed_commercial_rate", sa.Numeric(6, 2), nullable=True, comment="Field 125"
        ),
        sa.Column(
            "ed_commercial_amount",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 126",
        ),
        # =====================================================================
        # Energy Charges - Industrial (Fields 127-129)
        # =====================================================================
        sa.Column(
            "ec_industrial_units",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 127",
        ),
        sa.Column(
            "ec_industrial_rate", sa.Numeric(10, 4), nullable=True, comment="Field 128"
        ),
        sa.Column(
            "ec_industrial_charges",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 129",
        ),
        # =====================================================================
        # Energy Charges - Residential (Fields 130-132)
        # =====================================================================
        sa.Column(
            "ec_residential_units",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 130",
        ),
        sa.Column(
            "ec_residential_rate",
            sa.Numeric(10, 4),
            nullable=True,
            comment="Field 131",
        ),
        sa.Column(
            "ec_residential_charges",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 132",
        ),
        # =====================================================================
        # Energy Charges - Commercial (Fields 133-135)
        # =====================================================================
        sa.Column(
            "ec_commercial_units",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 133",
        ),
        sa.Column(
            "ec_commercial_rate", sa.Numeric(10, 4), nullable=True, comment="Field 134"
        ),
        sa.Column(
            "ec_commercial_charges",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 135",
        ),
        # =====================================================================
        # Bill Components (Fields 136-148)
        # =====================================================================
        sa.Column(
            "demand_charges", sa.Numeric(14, 2), nullable=True, comment="Field 136"
        ),
        sa.Column(
            "wheeling_charges", sa.Numeric(14, 2), nullable=True, comment="Field 137"
        ),
        sa.Column(
            "energy_charges", sa.Numeric(14, 2), nullable=True, comment="Field 138"
        ),
        sa.Column(
            "tod_tariff_ec", sa.Numeric(14, 2), nullable=True, comment="Field 139"
        ),
        sa.Column("fac", sa.Numeric(14, 2), nullable=True, comment="Field 140"),
        sa.Column(
            "electricity_duty", sa.Numeric(14, 2), nullable=True, comment="Field 141"
        ),
        sa.Column(
            "other_charges", sa.Numeric(14, 2), nullable=True, comment="Field 142"
        ),
        sa.Column(
            "tax_on_sale", sa.Numeric(14, 2), nullable=True, comment="Field 143"
        ),
        sa.Column(
            "pf_penal_charges",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 144: P.F. Penal Charges/P.F. Inc.",
        ),
        sa.Column(
            "charges_excess_demand",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 145",
        ),
        sa.Column(
            "nddf_benefits", sa.Numeric(14, 2), nullable=True, comment="Field 146"
        ),
        sa.Column(
            "debit_bill_adjustment",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 147",
        ),
        sa.Column(
            "total_current_bill", sa.Numeric(14, 2), nullable=True, comment="Field 148"
        ),
        # =====================================================================
        # Arrears & Interest (Fields 149-152)
        # =====================================================================
        sa.Column(
            "current_interest", sa.Numeric(14, 2), nullable=True, comment="Field 149"
        ),
        sa.Column(
            "principal_arrears", sa.Numeric(14, 2), nullable=True, comment="Field 150"
        ),
        sa.Column(
            "interest_arrears", sa.Numeric(14, 2), nullable=True, comment="Field 151"
        ),
        sa.Column(
            "total_bill_rounded",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 152: Total Bill (Rounded) Rs.",
        ),
        # =====================================================================
        # Payment Details (Fields 153-156)
        # =====================================================================
        sa.Column(
            "delayed_payment_charges",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 153",
        ),
        sa.Column(
            "amount_payable_after_date",
            sa.Date,
            nullable=True,
            comment="Field 154: Amount Payable After (date)",
        ),
        sa.Column(
            "amount_payable_after_amount",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 155: Amount Payable After (amount)",
        ),
        sa.Column(
            "amount_in_words", sa.Text, nullable=True, comment="Field 156"
        ),
        # =====================================================================
        # Solar Tariff - Slot A: 0000-0600 & 2200-2400 Hrs (Fields 157-165)
        # =====================================================================
        sa.Column(
            "solar_slot_a_import_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 157",
        ),
        sa.Column(
            "solar_slot_a_import_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 158",
        ),
        sa.Column(
            "solar_slot_a_import_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 159",
        ),
        sa.Column(
            "solar_slot_a_export_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 160",
        ),
        sa.Column(
            "solar_slot_a_export_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 161",
        ),
        sa.Column(
            "solar_slot_a_export_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 162",
        ),
        sa.Column(
            "solar_slot_a_gen_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 163",
        ),
        sa.Column(
            "solar_slot_a_gen_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 164",
        ),
        sa.Column(
            "solar_slot_a_gen_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 165",
        ),
        # =====================================================================
        # Solar Tariff - Slot B: 0600-0900 & 1200-1800 Hrs (Fields 166-174)
        # =====================================================================
        sa.Column(
            "solar_slot_b_import_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 166",
        ),
        sa.Column(
            "solar_slot_b_import_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 167",
        ),
        sa.Column(
            "solar_slot_b_import_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 168",
        ),
        sa.Column(
            "solar_slot_b_export_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 169",
        ),
        sa.Column(
            "solar_slot_b_export_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 170",
        ),
        sa.Column(
            "solar_slot_b_export_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 171",
        ),
        sa.Column(
            "solar_slot_b_gen_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 172",
        ),
        sa.Column(
            "solar_slot_b_gen_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 173",
        ),
        sa.Column(
            "solar_slot_b_gen_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 174",
        ),
        # =====================================================================
        # Solar Tariff - Slot C: 0900-1200 Hrs (Fields 175-183)
        # =====================================================================
        sa.Column(
            "solar_slot_c_import_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 175",
        ),
        sa.Column(
            "solar_slot_c_import_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 176",
        ),
        sa.Column(
            "solar_slot_c_import_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 177",
        ),
        sa.Column(
            "solar_slot_c_export_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 178",
        ),
        sa.Column(
            "solar_slot_c_export_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 179",
        ),
        sa.Column(
            "solar_slot_c_export_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 180",
        ),
        sa.Column(
            "solar_slot_c_gen_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 181",
        ),
        sa.Column(
            "solar_slot_c_gen_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 182",
        ),
        sa.Column(
            "solar_slot_c_gen_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 183",
        ),
        # =====================================================================
        # Solar Tariff - Slot D: 1800-2200 Hrs (Fields 184-192)
        # =====================================================================
        sa.Column(
            "solar_slot_d_import_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 184",
        ),
        sa.Column(
            "solar_slot_d_import_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 185",
        ),
        sa.Column(
            "solar_slot_d_import_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 186",
        ),
        sa.Column(
            "solar_slot_d_export_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 187",
        ),
        sa.Column(
            "solar_slot_d_export_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 188",
        ),
        sa.Column(
            "solar_slot_d_export_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 189",
        ),
        sa.Column(
            "solar_slot_d_gen_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 190",
        ),
        sa.Column(
            "solar_slot_d_gen_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 191",
        ),
        sa.Column(
            "solar_slot_d_gen_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 192",
        ),
        # =====================================================================
        # Solar Tariff - Total (Fields 193-201)
        # =====================================================================
        sa.Column(
            "solar_total_import_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 193",
        ),
        sa.Column(
            "solar_total_import_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 194",
        ),
        sa.Column(
            "solar_total_import_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 195",
        ),
        sa.Column(
            "solar_total_export_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 196",
        ),
        sa.Column(
            "solar_total_export_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 197",
        ),
        sa.Column(
            "solar_total_export_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 198",
        ),
        sa.Column(
            "solar_total_gen_current",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 199",
        ),
        sa.Column(
            "solar_total_gen_previous",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 200",
        ),
        sa.Column(
            "solar_total_gen_units",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 201",
        ),
        # =====================================================================
        # Banking (Fields 202-206)
        # =====================================================================
        sa.Column(
            "offset_units", sa.Numeric(14, 3), nullable=True, comment="Field 202"
        ),
        sa.Column(
            "previous_banked", sa.Numeric(14, 3), nullable=True, comment="Field 203"
        ),
        sa.Column(
            "current_banked", sa.Numeric(14, 3), nullable=True, comment="Field 204"
        ),
        sa.Column(
            "banking_charge_unit",
            sa.Numeric(14, 3),
            nullable=True,
            comment="Field 205",
        ),
        sa.Column(
            "billed_units", sa.Numeric(14, 3), nullable=True, comment="Field 206"
        ),
        # =====================================================================
        # Payment Dates (Fields 207-210)
        # =====================================================================
        sa.Column("bill_date", sa.Date, nullable=True, comment="Field 207"),
        sa.Column("due_date", sa.Date, nullable=True, comment="Field 208"),
        sa.Column("if_paid_upto", sa.Date, nullable=True, comment="Field 209"),
        sa.Column("if_paid_after", sa.Date, nullable=True, comment="Field 210"),
        # =====================================================================
        # Payment Amounts (Fields 211-214)
        # =====================================================================
        sa.Column(
            "bill_date_amount", sa.Numeric(14, 2), nullable=True, comment="Field 211"
        ),
        sa.Column(
            "due_date_amount", sa.Numeric(14, 2), nullable=True, comment="Field 212"
        ),
        sa.Column(
            "if_paid_upto_amount",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 213",
        ),
        sa.Column(
            "if_paid_after_amount",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 214",
        ),
        # =====================================================================
        # Last Payment & Message (Fields 215-217)
        # =====================================================================
        sa.Column(
            "last_receipt_no_date",
            sa.String(100),
            nullable=True,
            comment="Field 215",
        ),
        sa.Column(
            "last_month_payment",
            sa.Numeric(14, 2),
            nullable=True,
            comment="Field 216",
        ),
        sa.Column("message", sa.Text, nullable=True, comment="Field 217"),
        # =====================================================================
        # Timestamps
        # =====================================================================
        sa.Column(
            "created_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        sa.Column(
            "updated_at",
            TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("NOW()"),
        ),
        comment="Parsed bill data with 218 fields extracted from PDF",
    )

    # Create indexes
    op.create_index(
        "ix_bill_parsed_data_bill_id", "bill_parsed_data", ["bill_id"]
    )
    op.create_index(
        "ix_bill_parsed_data_validation_status",
        "bill_parsed_data",
        ["validation_status"],
    )
    op.create_index(
        "ix_bill_parsed_data_consumer_no", "bill_parsed_data", ["consumer_no"]
    )


def downgrade() -> None:
    # Drop bill_parsed_data table and indexes
    op.drop_index("ix_bill_parsed_data_consumer_no", table_name="bill_parsed_data")
    op.drop_index(
        "ix_bill_parsed_data_validation_status", table_name="bill_parsed_data"
    )
    op.drop_index("ix_bill_parsed_data_bill_id", table_name="bill_parsed_data")
    op.drop_table("bill_parsed_data")

    # Remove parsing_status from bills
    op.drop_index("ix_bills_parsing_status", table_name="bills")
    op.drop_column("bills", "parsing_status")

    # Remove bill_id from jobs
    op.drop_index("ix_jobs_bill_id", table_name="jobs")
    op.drop_constraint("fk_jobs_bill_id", "jobs", type_="foreignkey")
    op.drop_column("jobs", "bill_id")

    # Note: Cannot remove 'parsing' from job_type_enum in PostgreSQL
    # The enum value will remain but unused
