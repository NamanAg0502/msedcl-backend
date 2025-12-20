"""BillParsedData model for storing extracted fields from PDF bills."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    Column,
    String,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
import uuid

from src.db.base import Base
from src.core.config import settings


class BillParsedData(Base):
    """Parsed bill data with fields extracted from PDF."""

    __tablename__ = "bill_parsed_data"
    __table_args__ = (
        {"schema": settings.DATABASE_SCHEMA}
        if settings.DATABASE_SCHEMA != "public"
        else None
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    bill_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            f"{settings.DATABASE_SCHEMA}.bills.id"
            if settings.DATABASE_SCHEMA != "public"
            else "bills.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        unique=True,
        index=True,
    )

    # Validation metadata
    validation_status = Column(String(20), default="pending", nullable=False, index=True)
    validation_issues = Column(JSONB, nullable=True)
    parser_used = Column(String(50), nullable=True)
    parsed_at = Column(DateTime(timezone=True), nullable=True)

    # Consumer Details (Fields 0-29)
    consumer_no = Column(String(50), nullable=True)
    consumer_name = Column(String(255), nullable=True)
    address = Column(Text, nullable=True)
    village = Column(String(100), nullable=True)
    pincode = Column(String(10), nullable=True)
    email_id = Column(String(255), nullable=True)
    mobile_no = Column(String(20), nullable=True)
    activity = Column(String(100), nullable=True)
    meter_no = Column(String(50), nullable=True)
    sanctioned_load_kw = Column(Numeric(12, 2), nullable=True)
    connected_load_kw = Column(Numeric(12, 2), nullable=True)
    contract_demand_kva = Column(Numeric(12, 2), nullable=True)
    con_demand_40_percent = Column(Numeric(12, 2), nullable=True)
    con_demand_50_percent = Column(Numeric(12, 2), nullable=True)
    con_demand_60_percent = Column(Numeric(12, 2), nullable=True)
    tariff = Column(String(50), nullable=True)
    seasonal = Column(String(50), nullable=True)
    urban_rural_flag = Column(String(20), nullable=True)
    express_feeder_flag = Column(String(10), nullable=True)
    feeder_voltage_kv = Column(Numeric(10, 2), nullable=True)
    dtc = Column(String(50), nullable=True)
    pc_mr_route_seq = Column(String(50), nullable=True)
    bu = Column(String(50), nullable=True)
    pc = Column(String(50), nullable=True)
    date_of_connection = Column(Date, nullable=True)
    category = Column(String(50), nullable=True)
    gstin = Column(String(50), nullable=True)
    supply_at = Column(String(100), nullable=True)
    elec_duty = Column(String(50), nullable=True)
    pan = Column(String(20), nullable=True)

    # Previous Highest & Security (Fields 30-35)
    prev_highest_month = Column(String(20), nullable=True)
    prev_highest_bill_demand_kva = Column(Numeric(12, 2), nullable=True)
    security_deposit_held = Column(Numeric(14, 2), nullable=True)
    bank_guarantee = Column(Numeric(14, 2), nullable=True)
    addl_sd_demanded = Column(Numeric(14, 2), nullable=True)
    sd_arrears = Column(Numeric(14, 2), nullable=True)

    # Bill Info & Location (Fields 36-39)
    bill_month_of = Column(String(50), nullable=True)
    circle = Column(String(100), nullable=True)
    division = Column(String(100), nullable=True)
    sub_division = Column(String(100), nullable=True)

    # TOD Zone 1: 2200-0600 Hrs (Fields 40-43)
    tod_zone1_rate = Column(Numeric(10, 4), nullable=True)
    tod_zone1_units = Column(Numeric(14, 2), nullable=True)
    tod_zone1_demand = Column(Numeric(12, 2), nullable=True)
    tod_zone1_charges = Column(Numeric(14, 2), nullable=True)

    # TOD Zone 2: 0600-0900 & 1200-1800 Hrs (Fields 44-47)
    tod_zone2_rate = Column(Numeric(10, 4), nullable=True)
    tod_zone2_units = Column(Numeric(14, 2), nullable=True)
    tod_zone2_demand = Column(Numeric(12, 2), nullable=True)
    tod_zone2_charges = Column(Numeric(14, 2), nullable=True)

    # TOD Zone 3: 0900-1200 Hrs (Fields 48-51)
    tod_zone3_rate = Column(Numeric(10, 4), nullable=True)
    tod_zone3_units = Column(Numeric(14, 2), nullable=True)
    tod_zone3_demand = Column(Numeric(12, 2), nullable=True)
    tod_zone3_charges = Column(Numeric(14, 2), nullable=True)

    # TOD Zone 4: 1800-2200 Hrs (Fields 52-55)
    tod_zone4_rate = Column(Numeric(10, 4), nullable=True)
    tod_zone4_units = Column(Numeric(14, 2), nullable=True)
    tod_zone4_demand = Column(Numeric(12, 2), nullable=True)
    tod_zone4_charges = Column(Numeric(14, 2), nullable=True)

    # Reading Details - Current (Fields 56-62)
    reading_date_current = Column(Date, nullable=True)
    reading_current_kwh = Column(Numeric(14, 3), nullable=True)
    reading_current_kvah = Column(Numeric(14, 3), nullable=True)
    reading_current_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    reading_current_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    reading_current_kw_md = Column(Numeric(12, 3), nullable=True)
    reading_current_kva_md = Column(Numeric(12, 3), nullable=True)

    # Reading Details - Previous (Fields 63-69)
    reading_date_previous = Column(Date, nullable=True)
    reading_previous_kwh = Column(Numeric(14, 3), nullable=True)
    reading_previous_kvah = Column(Numeric(14, 3), nullable=True)
    reading_previous_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    reading_previous_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    reading_previous_kw_md = Column(Numeric(12, 3), nullable=True)
    reading_previous_kva_md = Column(Numeric(12, 3), nullable=True)

    # Difference (Fields 70-75)
    difference_kwh = Column(Numeric(14, 3), nullable=True)
    difference_kvah = Column(Numeric(14, 3), nullable=True)
    difference_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    difference_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    difference_kw_md = Column(Numeric(12, 3), nullable=True)
    difference_kva_md = Column(Numeric(12, 3), nullable=True)

    # Multiplying Factor (Fields 76-81)
    mf_kwh = Column(Numeric(10, 3), nullable=True)
    mf_kvah = Column(Numeric(10, 3), nullable=True)
    mf_rkvah_lag = Column(Numeric(10, 3), nullable=True)
    mf_rkvah_lead = Column(Numeric(10, 3), nullable=True)
    mf_kw_md = Column(Numeric(10, 3), nullable=True)
    mf_kva_md = Column(Numeric(10, 3), nullable=True)

    # Consumption (Fields 82-87)
    consumption_kwh = Column(Numeric(14, 3), nullable=True)
    consumption_kvah = Column(Numeric(14, 3), nullable=True)
    consumption_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    consumption_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    consumption_kw_md = Column(Numeric(12, 3), nullable=True)
    consumption_kva_md = Column(Numeric(12, 3), nullable=True)

    # LT Metering (Fields 88-93)
    lt_metering_kwh = Column(Numeric(14, 3), nullable=True)
    lt_metering_kvah = Column(Numeric(14, 3), nullable=True)
    lt_metering_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    lt_metering_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    lt_metering_kw_md = Column(Numeric(12, 3), nullable=True)
    lt_metering_kva_md = Column(Numeric(12, 3), nullable=True)

    # Adjustment (Fields 94-99)
    adjustment_kwh = Column(Numeric(14, 3), nullable=True)
    adjustment_kvah = Column(Numeric(14, 3), nullable=True)
    adjustment_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    adjustment_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    adjustment_kw_md = Column(Numeric(12, 3), nullable=True)
    adjustment_kva_md = Column(Numeric(12, 3), nullable=True)

    # Assessed Consumption (Fields 100-105)
    assessed_consump_kwh = Column(Numeric(14, 3), nullable=True)
    assessed_consump_kvah = Column(Numeric(14, 3), nullable=True)
    assessed_consump_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    assessed_consump_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    assessed_consump_kw_md = Column(Numeric(12, 3), nullable=True)
    assessed_consump_kva_md = Column(Numeric(12, 3), nullable=True)

    # Total Consumption (Fields 106-111)
    total_consumption_kwh = Column(Numeric(14, 3), nullable=True)
    total_consumption_kvah = Column(Numeric(14, 3), nullable=True)
    total_consumption_rkvah_lag = Column(Numeric(14, 3), nullable=True)
    total_consumption_rkvah_lead = Column(Numeric(14, 3), nullable=True)
    total_consumption_kw_md = Column(Numeric(12, 3), nullable=True)
    total_consumption_kva_md = Column(Numeric(12, 3), nullable=True)

    # Billing Demand & Power Factor (Fields 112-117)
    billed_demand_kva = Column(Numeric(12, 2), nullable=True)
    billed_demand_rate = Column(Numeric(12, 2), nullable=True)
    assessed_pf = Column(Numeric(6, 4), nullable=True)
    avg_pf = Column(Numeric(6, 4), nullable=True)
    billed_pf = Column(Numeric(6, 4), nullable=True)
    load_factor = Column(Numeric(6, 2), nullable=True)

    # Electricity Duty - Industrial (Fields 118-120)
    ed_industrial_base = Column(Numeric(14, 2), nullable=True)
    ed_industrial_rate = Column(Numeric(6, 2), nullable=True)
    ed_industrial_amount = Column(Numeric(14, 2), nullable=True)

    # Electricity Duty - Residential (Fields 121-123)
    ed_residential_base = Column(Numeric(14, 2), nullable=True)
    ed_residential_rate = Column(Numeric(6, 2), nullable=True)
    ed_residential_amount = Column(Numeric(14, 2), nullable=True)

    # Electricity Duty - Commercial (Fields 124-126)
    ed_commercial_base = Column(Numeric(14, 2), nullable=True)
    ed_commercial_rate = Column(Numeric(6, 2), nullable=True)
    ed_commercial_amount = Column(Numeric(14, 2), nullable=True)

    # Energy Charges - Industrial (Fields 127-129)
    ec_industrial_units = Column(Numeric(14, 2), nullable=True)
    ec_industrial_rate = Column(Numeric(10, 4), nullable=True)
    ec_industrial_charges = Column(Numeric(14, 2), nullable=True)

    # Energy Charges - Residential (Fields 130-132)
    ec_residential_units = Column(Numeric(14, 2), nullable=True)
    ec_residential_rate = Column(Numeric(10, 4), nullable=True)
    ec_residential_charges = Column(Numeric(14, 2), nullable=True)

    # Energy Charges - Commercial (Fields 133-135)
    ec_commercial_units = Column(Numeric(14, 2), nullable=True)
    ec_commercial_rate = Column(Numeric(10, 4), nullable=True)
    ec_commercial_charges = Column(Numeric(14, 2), nullable=True)

    # Bill Components (Fields 136-148)
    demand_charges = Column(Numeric(14, 2), nullable=True)
    wheeling_charges = Column(Numeric(14, 2), nullable=True)
    wheeling_rate = Column(Numeric(10, 4), nullable=True)
    energy_charges = Column(Numeric(14, 2), nullable=True)
    tod_tariff_ec = Column(Numeric(14, 2), nullable=True)
    fac = Column(Numeric(14, 2), nullable=True)
    fac_rate = Column(Numeric(10, 4), nullable=True)
    electricity_duty = Column(Numeric(14, 2), nullable=True)
    other_charges = Column(Numeric(14, 2), nullable=True)
    tax_on_sale = Column(Numeric(14, 2), nullable=True)
    tax_rate = Column(Numeric(10, 4), nullable=True)
    pf_penal_charges = Column(Numeric(14, 2), nullable=True)
    charges_excess_demand = Column(Numeric(14, 2), nullable=True)
    nddf_benefits = Column(Numeric(14, 2), nullable=True)
    debit_bill_adjustment = Column(Numeric(14, 2), nullable=True)
    total_current_bill = Column(Numeric(14, 2), nullable=True)

    # Arrears & Interest (Fields 149-152)
    current_interest = Column(Numeric(14, 2), nullable=True)
    principal_arrears = Column(Numeric(14, 2), nullable=True)
    interest_arrears = Column(Numeric(14, 2), nullable=True)
    total_bill_rounded = Column(Numeric(14, 2), nullable=True)

    # Payment Details (Fields 153-156)
    delayed_payment_charges = Column(Numeric(14, 2), nullable=True)
    amount_payable_after_date = Column(Date, nullable=True)
    amount_payable_after_amount = Column(Numeric(14, 2), nullable=True)
    amount_in_words = Column(Text, nullable=True)

    # Solar Meter Numbers
    solar_export_meter_no = Column(String(50), nullable=True)
    solar_gen_meter_no = Column(String(50), nullable=True)

    # Solar Tariff - Slot A (Fields 157-165)
    solar_slot_a_import_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_import_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_import_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_export_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_export_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_export_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_gen_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_gen_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_a_gen_units = Column(Numeric(14, 3), nullable=True)

    # Solar Tariff - Slot B (Fields 166-174)
    solar_slot_b_import_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_import_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_import_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_export_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_export_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_export_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_gen_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_gen_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_b_gen_units = Column(Numeric(14, 3), nullable=True)

    # Solar Tariff - Slot C (Fields 175-183)
    solar_slot_c_import_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_import_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_import_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_export_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_export_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_export_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_gen_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_gen_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_c_gen_units = Column(Numeric(14, 3), nullable=True)

    # Solar Tariff - Slot D (Fields 184-192)
    solar_slot_d_import_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_import_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_import_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_export_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_export_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_export_units = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_gen_current = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_gen_previous = Column(Numeric(14, 3), nullable=True)
    solar_slot_d_gen_units = Column(Numeric(14, 3), nullable=True)

    # Solar Tariff - Total (Fields 193-201)
    solar_total_import_current = Column(Numeric(14, 3), nullable=True)
    solar_total_import_previous = Column(Numeric(14, 3), nullable=True)
    solar_total_import_units = Column(Numeric(14, 3), nullable=True)
    solar_total_export_current = Column(Numeric(14, 3), nullable=True)
    solar_total_export_previous = Column(Numeric(14, 3), nullable=True)
    solar_total_export_units = Column(Numeric(14, 3), nullable=True)
    solar_total_gen_current = Column(Numeric(14, 3), nullable=True)
    solar_total_gen_previous = Column(Numeric(14, 3), nullable=True)
    solar_total_gen_units = Column(Numeric(14, 3), nullable=True)

    # Banking (Fields 202-206)
    offset_units = Column(Numeric(14, 3), nullable=True)
    previous_banked = Column(Numeric(14, 3), nullable=True)
    current_banked = Column(Numeric(14, 3), nullable=True)
    banking_charge_unit = Column(Numeric(14, 3), nullable=True)
    billed_units = Column(Numeric(14, 3), nullable=True)

    # Payment Dates (Fields 207-210)
    bill_date = Column(Date, nullable=True)
    due_date = Column(Date, nullable=True)
    if_paid_upto = Column(Date, nullable=True)
    if_paid_after = Column(Date, nullable=True)

    # Payment Amounts (Fields 211-214)
    bill_date_amount = Column(Numeric(14, 2), nullable=True)
    due_date_amount = Column(Numeric(14, 2), nullable=True)
    if_paid_upto_amount = Column(Numeric(14, 2), nullable=True)
    if_paid_after_amount = Column(Numeric(14, 2), nullable=True)

    # Last Payment & Message (Fields 215-217)
    last_receipt_no_date = Column(String(100), nullable=True)
    last_month_payment = Column(Numeric(14, 2), nullable=True)
    message = Column(Text, nullable=True)

    # Incentives, Rebates & Subsidies
    prompt_payment_discount = Column(Numeric(14, 2), nullable=True)
    load_factor_incentive = Column(Numeric(14, 2), nullable=True)
    incremental_consumption_rebate = Column(Numeric(14, 2), nullable=True)
    bulk_consumption_rebate = Column(Numeric(14, 2), nullable=True)
    tax_collection_at_source = Column(Numeric(14, 2), nullable=True)
    region_subsidy = Column(Numeric(14, 2), nullable=True)
    textile_subsidy = Column(Numeric(14, 2), nullable=True)
    govt_subsidy = Column(Numeric(14, 2), nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    def __repr__(self) -> str:
        return f"<BillParsedData bill_id={self.bill_id}>"

    def to_dict(self) -> Dict[str, Any]:
        """Convert model to dictionary for CSV export."""
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}
