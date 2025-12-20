"""SQLAlchemy Core table definitions for MSEDCL automation system"""

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB, TIMESTAMP, UUID

from src.db.base import metadata
from src.models.enums import (
    ConsumerStatus,
    ErrorType,
    JobStatus,
    JobType,
    ParsingStatus,
    WorkflowStage,
)

# ============================================================================
# CONSUMERS TABLE
# ============================================================================

consumers = Table(
    "consumers",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "msedcl_consumer_id",
        String(50),
        nullable=False,
        unique=True,
        index=True,
        comment="MSEDCL consumer number",
    ),
    Column(
        "login_name",
        String(100),
        nullable=False,
        unique=True,
        comment="MSEDCL portal login username",
    ),
    Column(
        "password_encrypted",
        Text,
        nullable=False,
        comment="Encrypted password for MSEDCL portal",
    ),
    Column(
        "email_assigned",
        String(255),
        nullable=False,
        unique=True,
        index=True,
        comment="Email address assigned to this consumer account",
    ),
    Column(
        "mobile_number",
        String(20),
        nullable=True,
        comment="Mobile number for consumer account",
    ),
    Column(
        "status",
        ENUM(ConsumerStatus, name="consumer_status_enum", create_type=False),
        nullable=False,
        server_default=text("'pending'"),
        comment="Consumer account status",
    ),
    Column(
        "last_bill_date",
        Date,
        nullable=True,
        comment="Date of the last bill downloaded",
    ),
    Column(
        "last_sync_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp of last successful sync",
    ),
    Column(
        "failure_reason",
        Text,
        nullable=True,
        comment="Reason for failure if status is failed",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    Column(
        "updated_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="Record last update timestamp",
    ),
    comment="Consumer accounts for MSEDCL bill automation",
)


# ============================================================================
# BILLS TABLE
# ============================================================================

bills = Table(
    "bills",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "consumer_id",
        UUID(as_uuid=True),
        ForeignKey("consumers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Reference to consumer",
    ),
    Column(
        "bill_month",
        Date,
        nullable=False,
        comment="First day of the billing month (YYYY-MM-01)",
    ),
    Column("bill_number", String(50), nullable=True, comment="MSEDCL bill number"),
    Column("amount", Numeric(10, 2), nullable=True, comment="Bill amount in INR"),
    Column("due_date", Date, nullable=True, comment="Bill due date"),
    Column(
        "storage_path",
        Text,
        nullable=False,
        comment="Path to bill PDF in cloud storage (e.g., R2)",
    ),
    Column(
        "storage_url",
        Text,
        nullable=True,
        comment="Presigned URL for bill PDF (regenerated on demand)",
    ),
    Column(
        "metadata",
        JSONB,
        nullable=True,
        comment="Extra bill information (units, charges breakdown, etc.)",
    ),
    Column(
        "downloaded_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Timestamp when bill was downloaded",
    ),
    Column(
        "parsing_status",
        String(20),
        nullable=False,
        server_default=text("'pending'"),
        index=True,
        comment="Bill parsing status: pending, processing, completed, failed",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    UniqueConstraint("consumer_id", "bill_month", name="uq_bills_consumer_month"),
    comment="Downloaded bills for consumers",
)


# ============================================================================
# JOBS TABLE
# ============================================================================

jobs = Table(
    "jobs",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "type",
        ENUM(
            "registration", "sync", "parsing", name="job_type_enum", create_type=False
        ),
        nullable=False,
        comment="Type of job (registration, sync, or parsing)",
    ),
    Column(
        "consumer_id",
        UUID(as_uuid=True),
        ForeignKey("consumers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Reference to consumer",
    ),
    Column(
        "bill_id",
        UUID(as_uuid=True),
        ForeignKey("bills.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="Reference to bill (for parsing jobs)",
    ),
    Column(
        "status",
        ENUM(
            "pending",
            "processing",
            "waiting_retry",
            "completed",
            "failed",
            "failed_permanent",
            name="job_status_enum",
            create_type=False,
        ),
        nullable=False,
        server_default=text("'pending'"),
        index=True,
        comment="Current job status",
    ),
    Column(
        "stage",
        String(50),
        nullable=True,
        index=True,
        comment="Current workflow stage (e.g., reg_started, sync_login_completed)",
    ),
    Column(
        "priority",
        Integer,
        nullable=False,
        server_default=text("1"),
        index=True,
        comment="Job priority (higher = more important)",
    ),
    Column(
        "attempt",
        Integer,
        nullable=False,
        server_default=text("0"),
        comment="Number of execution attempts",
    ),
    Column(
        "retry_after",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job can be retried",
    ),
    Column(
        "claimed_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job was claimed by worker",
    ),
    Column(
        "claimed_by",
        String(100),
        nullable=True,
        comment="Worker identifier that claimed job",
    ),
    Column("error_message", Text, nullable=True, comment="Error message if job failed"),
    Column(
        "error_code", String(50), nullable=True, comment="Error code for categorization"
    ),
    Column(
        "bills_pending",
        JSONB,
        nullable=True,
        comment="Array of bill months pending download",
    ),
    Column(
        "bills_completed",
        JSONB,
        nullable=True,
        comment="Array of bill months successfully downloaded",
    ),
    Column(
        "started_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job execution started",
    ),
    Column(
        "completed_at",
        TIMESTAMP(timezone=True),
        nullable=True,
        comment="Timestamp when job execution completed",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    Column(
        "updated_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="Record last update timestamp",
    ),
    Index(
        "ix_jobs_queue",
        "status",
        text("priority DESC"),
        "created_at",
    ),
    comment="Background jobs for registration and bill synchronization",
)


# ============================================================================
# FAILURE LOGS TABLE
# ============================================================================

failure_logs = Table(
    "failure_logs",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "job_id",
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        comment="Reference to job that failed",
    ),
    Column(
        "consumer_id",
        UUID(as_uuid=True),
        ForeignKey("consumers.id", ondelete="CASCADE"),
        nullable=False,
        comment="Reference to consumer",
    ),
    Column(
        "error_type",
        ENUM(ErrorType, name="error_type_enum", create_type=False),
        nullable=False,
        comment="Category of error",
    ),
    Column("error_code", String(50), nullable=True, comment="Specific error code"),
    Column(
        "error_message", Text, nullable=False, comment="Human-readable error message"
    ),
    Column("stack_trace", Text, nullable=True, comment="Full stack trace if available"),
    Column(
        "context",
        JSONB,
        nullable=True,
        comment="Additional context (step, url, screenshot_path, etc.)",
    ),
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Record creation timestamp",
    ),
    comment="Failure logs for debugging and monitoring",
)


# ============================================================================
# BILL PARSED DATA TABLE - 218 extracted fields from PDF
# ============================================================================

bill_parsed_data = Table(
    "bill_parsed_data",
    metadata,
    Column(
        "id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "bill_id",
        UUID(as_uuid=True),
        ForeignKey("bills.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
        comment="Reference to bill (one parsed record per bill)",
    ),
    # Validation metadata
    Column(
        "validation_status",
        String(20),
        nullable=False,
        server_default=text("'pending'"),
        index=True,
        comment="Validation status: pending, valid, warnings, errors",
    ),
    Column(
        "validation_issues",
        JSONB,
        nullable=True,
        comment="Array of {field, message, severity}",
    ),
    Column("parser_used", String(50), nullable=True, comment="MinerU 2.5, Docling"),
    Column("parsed_at", TIMESTAMP(timezone=True), nullable=True),
    # Consumer Details (Fields 0-29)
    Column("consumer_no", String(50), nullable=True),
    Column("consumer_name", String(255), nullable=True),
    Column("address", Text, nullable=True),
    Column("village", String(100), nullable=True),
    Column("pincode", String(10), nullable=True),
    Column("email_id", String(255), nullable=True),
    Column("mobile_no", String(20), nullable=True),
    Column("activity", String(100), nullable=True),
    Column("meter_no", String(50), nullable=True),
    Column("sanctioned_load_kw", Numeric(12, 2), nullable=True),
    Column("connected_load_kw", Numeric(12, 2), nullable=True),
    Column("contract_demand_kva", Numeric(12, 2), nullable=True),
    Column("con_demand_40_percent", Numeric(12, 2), nullable=True),
    Column("con_demand_50_percent", Numeric(12, 2), nullable=True),
    Column("con_demand_60_percent", Numeric(12, 2), nullable=True),
    Column("tariff", String(50), nullable=True),
    Column("seasonal", String(50), nullable=True),
    Column("urban_rural_flag", String(20), nullable=True),
    Column("express_feeder_flag", String(10), nullable=True),
    Column("feeder_voltage_kv", Numeric(10, 2), nullable=True),
    Column("dtc", String(50), nullable=True),
    Column("pc_mr_route_seq", String(50), nullable=True),
    Column("bu", String(50), nullable=True),
    Column("pc", String(50), nullable=True),
    Column("date_of_connection", Date, nullable=True),
    Column("category", String(50), nullable=True),
    Column("gstin", String(50), nullable=True),
    Column("supply_at", String(100), nullable=True),
    Column("elec_duty", String(50), nullable=True),
    Column("pan", String(20), nullable=True),
    # Previous Highest & Security (Fields 30-35)
    Column("prev_highest_month", String(20), nullable=True),
    Column("prev_highest_bill_demand_kva", Numeric(12, 2), nullable=True),
    Column("security_deposit_held", Numeric(14, 2), nullable=True),
    Column("bank_guarantee", Numeric(14, 2), nullable=True),
    Column("addl_sd_demanded", Numeric(14, 2), nullable=True),
    Column("sd_arrears", Numeric(14, 2), nullable=True),
    # Bill Info & Location (Fields 36-39)
    Column("bill_month_of", String(50), nullable=True),
    Column("circle", String(100), nullable=True),
    Column("division", String(100), nullable=True),
    Column("sub_division", String(100), nullable=True),
    # TOD Zone 1: 2200-0600 Hrs (Fields 40-43)
    Column("tod_zone1_rate", Numeric(10, 4), nullable=True),
    Column("tod_zone1_units", Numeric(14, 2), nullable=True),
    Column("tod_zone1_demand", Numeric(12, 2), nullable=True),
    Column("tod_zone1_charges", Numeric(14, 2), nullable=True),
    # TOD Zone 2: 0600-0900 & 1200-1800 Hrs (Fields 44-47)
    Column("tod_zone2_rate", Numeric(10, 4), nullable=True),
    Column("tod_zone2_units", Numeric(14, 2), nullable=True),
    Column("tod_zone2_demand", Numeric(12, 2), nullable=True),
    Column("tod_zone2_charges", Numeric(14, 2), nullable=True),
    # TOD Zone 3: 0900-1200 Hrs (Fields 48-51)
    Column("tod_zone3_rate", Numeric(10, 4), nullable=True),
    Column("tod_zone3_units", Numeric(14, 2), nullable=True),
    Column("tod_zone3_demand", Numeric(12, 2), nullable=True),
    Column("tod_zone3_charges", Numeric(14, 2), nullable=True),
    # TOD Zone 4: 1800-2200 Hrs (Fields 52-55)
    Column("tod_zone4_rate", Numeric(10, 4), nullable=True),
    Column("tod_zone4_units", Numeric(14, 2), nullable=True),
    Column("tod_zone4_demand", Numeric(12, 2), nullable=True),
    Column("tod_zone4_charges", Numeric(14, 2), nullable=True),
    # Reading Details - Current (Fields 56-62)
    Column("reading_date_current", Date, nullable=True),
    Column("reading_current_kwh", Numeric(14, 3), nullable=True),
    Column("reading_current_kvah", Numeric(14, 3), nullable=True),
    Column("reading_current_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("reading_current_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("reading_current_kw_md", Numeric(12, 3), nullable=True),
    Column("reading_current_kva_md", Numeric(12, 3), nullable=True),
    # Reading Details - Previous (Fields 63-69)
    Column("reading_date_previous", Date, nullable=True),
    Column("reading_previous_kwh", Numeric(14, 3), nullable=True),
    Column("reading_previous_kvah", Numeric(14, 3), nullable=True),
    Column("reading_previous_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("reading_previous_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("reading_previous_kw_md", Numeric(12, 3), nullable=True),
    Column("reading_previous_kva_md", Numeric(12, 3), nullable=True),
    # Difference (Fields 70-75)
    Column("difference_kwh", Numeric(14, 3), nullable=True),
    Column("difference_kvah", Numeric(14, 3), nullable=True),
    Column("difference_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("difference_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("difference_kw_md", Numeric(12, 3), nullable=True),
    Column("difference_kva_md", Numeric(12, 3), nullable=True),
    # Multiplying Factor (Fields 76-81)
    Column("mf_kwh", Numeric(10, 3), nullable=True),
    Column("mf_kvah", Numeric(10, 3), nullable=True),
    Column("mf_rkvah_lag", Numeric(10, 3), nullable=True),
    Column("mf_rkvah_lead", Numeric(10, 3), nullable=True),
    Column("mf_kw_md", Numeric(10, 3), nullable=True),
    Column("mf_kva_md", Numeric(10, 3), nullable=True),
    # Consumption (Fields 82-87)
    Column("consumption_kwh", Numeric(14, 3), nullable=True),
    Column("consumption_kvah", Numeric(14, 3), nullable=True),
    Column("consumption_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("consumption_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("consumption_kw_md", Numeric(12, 3), nullable=True),
    Column("consumption_kva_md", Numeric(12, 3), nullable=True),
    # LT Metering (Fields 88-93)
    Column("lt_metering_kwh", Numeric(14, 3), nullable=True),
    Column("lt_metering_kvah", Numeric(14, 3), nullable=True),
    Column("lt_metering_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("lt_metering_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("lt_metering_kw_md", Numeric(12, 3), nullable=True),
    Column("lt_metering_kva_md", Numeric(12, 3), nullable=True),
    # Adjustment (Fields 94-99)
    Column("adjustment_kwh", Numeric(14, 3), nullable=True),
    Column("adjustment_kvah", Numeric(14, 3), nullable=True),
    Column("adjustment_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("adjustment_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("adjustment_kw_md", Numeric(12, 3), nullable=True),
    Column("adjustment_kva_md", Numeric(12, 3), nullable=True),
    # Assessed Consumption (Fields 100-105)
    Column("assessed_consump_kwh", Numeric(14, 3), nullable=True),
    Column("assessed_consump_kvah", Numeric(14, 3), nullable=True),
    Column("assessed_consump_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("assessed_consump_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("assessed_consump_kw_md", Numeric(12, 3), nullable=True),
    Column("assessed_consump_kva_md", Numeric(12, 3), nullable=True),
    # Total Consumption (Fields 106-111)
    Column("total_consumption_kwh", Numeric(14, 3), nullable=True),
    Column("total_consumption_kvah", Numeric(14, 3), nullable=True),
    Column("total_consumption_rkvah_lag", Numeric(14, 3), nullable=True),
    Column("total_consumption_rkvah_lead", Numeric(14, 3), nullable=True),
    Column("total_consumption_kw_md", Numeric(12, 3), nullable=True),
    Column("total_consumption_kva_md", Numeric(12, 3), nullable=True),
    # Billing Demand & Power Factor (Fields 112-117)
    Column("billed_demand_kva", Numeric(12, 2), nullable=True),
    Column("billed_demand_rate", Numeric(12, 2), nullable=True),
    Column("assessed_pf", Numeric(6, 4), nullable=True),
    Column("avg_pf", Numeric(6, 4), nullable=True),
    Column("billed_pf", Numeric(6, 4), nullable=True),
    Column("load_factor", Numeric(6, 2), nullable=True),
    # Electricity Duty - Industrial (Fields 118-120)
    Column("ed_industrial_base", Numeric(14, 2), nullable=True),
    Column("ed_industrial_rate", Numeric(6, 2), nullable=True),
    Column("ed_industrial_amount", Numeric(14, 2), nullable=True),
    # Electricity Duty - Residential (Fields 121-123)
    Column("ed_residential_base", Numeric(14, 2), nullable=True),
    Column("ed_residential_rate", Numeric(6, 2), nullable=True),
    Column("ed_residential_amount", Numeric(14, 2), nullable=True),
    # Electricity Duty - Commercial (Fields 124-126)
    Column("ed_commercial_base", Numeric(14, 2), nullable=True),
    Column("ed_commercial_rate", Numeric(6, 2), nullable=True),
    Column("ed_commercial_amount", Numeric(14, 2), nullable=True),
    # Energy Charges - Industrial (Fields 127-129)
    Column("ec_industrial_units", Numeric(14, 2), nullable=True),
    Column("ec_industrial_rate", Numeric(10, 4), nullable=True),
    Column("ec_industrial_charges", Numeric(14, 2), nullable=True),
    # Energy Charges - Residential (Fields 130-132)
    Column("ec_residential_units", Numeric(14, 2), nullable=True),
    Column("ec_residential_rate", Numeric(10, 4), nullable=True),
    Column("ec_residential_charges", Numeric(14, 2), nullable=True),
    # Energy Charges - Commercial (Fields 133-135)
    Column("ec_commercial_units", Numeric(14, 2), nullable=True),
    Column("ec_commercial_rate", Numeric(10, 4), nullable=True),
    Column("ec_commercial_charges", Numeric(14, 2), nullable=True),
    # Bill Components (Fields 136-148)
    Column("demand_charges", Numeric(14, 2), nullable=True),
    Column("wheeling_charges", Numeric(14, 2), nullable=True),
    Column("wheeling_rate", Numeric(10, 4), nullable=True),
    Column("energy_charges", Numeric(14, 2), nullable=True),
    Column("tod_tariff_ec", Numeric(14, 2), nullable=True),
    Column("fac", Numeric(14, 2), nullable=True),
    Column("fac_rate", Numeric(10, 4), nullable=True),
    Column("electricity_duty", Numeric(14, 2), nullable=True),
    Column("other_charges", Numeric(14, 2), nullable=True),
    Column("tax_on_sale", Numeric(14, 2), nullable=True),
    Column("tax_rate", Numeric(10, 4), nullable=True),
    Column("pf_penal_charges", Numeric(14, 2), nullable=True),
    Column("charges_excess_demand", Numeric(14, 2), nullable=True),
    Column("nddf_benefits", Numeric(14, 2), nullable=True),
    Column("debit_bill_adjustment", Numeric(14, 2), nullable=True),
    Column("total_current_bill", Numeric(14, 2), nullable=True),
    # Arrears & Interest (Fields 149-152)
    Column("current_interest", Numeric(14, 2), nullable=True),
    Column("principal_arrears", Numeric(14, 2), nullable=True),
    Column("interest_arrears", Numeric(14, 2), nullable=True),
    Column("total_bill_rounded", Numeric(14, 2), nullable=True),
    # Payment Details (Fields 153-156)
    Column("delayed_payment_charges", Numeric(14, 2), nullable=True),
    Column("amount_payable_after_date", Date, nullable=True),
    Column("amount_payable_after_amount", Numeric(14, 2), nullable=True),
    Column("amount_in_words", Text, nullable=True),
    # Solar Meter Numbers
    Column("solar_export_meter_no", String(50), nullable=True),
    Column("solar_gen_meter_no", String(50), nullable=True),
    # Solar Tariff - Slot A: 0000-0600 & 2200-2400 Hrs (Fields 157-165)
    Column("solar_slot_a_import_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_import_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_import_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_export_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_export_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_export_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_gen_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_gen_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_a_gen_units", Numeric(14, 3), nullable=True),
    # Solar Tariff - Slot B: 0600-0900 & 1200-1800 Hrs (Fields 166-174)
    Column("solar_slot_b_import_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_import_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_import_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_export_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_export_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_export_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_gen_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_gen_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_b_gen_units", Numeric(14, 3), nullable=True),
    # Solar Tariff - Slot C: 0900-1200 Hrs (Fields 175-183)
    Column("solar_slot_c_import_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_import_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_import_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_export_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_export_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_export_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_gen_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_gen_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_c_gen_units", Numeric(14, 3), nullable=True),
    # Solar Tariff - Slot D: 1800-2200 Hrs (Fields 184-192)
    Column("solar_slot_d_import_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_import_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_import_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_export_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_export_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_export_units", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_gen_current", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_gen_previous", Numeric(14, 3), nullable=True),
    Column("solar_slot_d_gen_units", Numeric(14, 3), nullable=True),
    # Solar Tariff - Total (Fields 193-201)
    Column("solar_total_import_current", Numeric(14, 3), nullable=True),
    Column("solar_total_import_previous", Numeric(14, 3), nullable=True),
    Column("solar_total_import_units", Numeric(14, 3), nullable=True),
    Column("solar_total_export_current", Numeric(14, 3), nullable=True),
    Column("solar_total_export_previous", Numeric(14, 3), nullable=True),
    Column("solar_total_export_units", Numeric(14, 3), nullable=True),
    Column("solar_total_gen_current", Numeric(14, 3), nullable=True),
    Column("solar_total_gen_previous", Numeric(14, 3), nullable=True),
    Column("solar_total_gen_units", Numeric(14, 3), nullable=True),
    # Banking (Fields 202-206)
    Column("offset_units", Numeric(14, 3), nullable=True),
    Column("previous_banked", Numeric(14, 3), nullable=True),
    Column("current_banked", Numeric(14, 3), nullable=True),
    Column("banking_charge_unit", Numeric(14, 3), nullable=True),
    Column("billed_units", Numeric(14, 3), nullable=True),
    # Payment Dates (Fields 207-210)
    Column("bill_date", Date, nullable=True),
    Column("due_date", Date, nullable=True),
    Column("if_paid_upto", Date, nullable=True),
    Column("if_paid_after", Date, nullable=True),
    # Payment Amounts (Fields 211-214)
    Column("bill_date_amount", Numeric(14, 2), nullable=True),
    Column("due_date_amount", Numeric(14, 2), nullable=True),
    Column("if_paid_upto_amount", Numeric(14, 2), nullable=True),
    Column("if_paid_after_amount", Numeric(14, 2), nullable=True),
    # Last Payment & Message (Fields 215-217)
    Column("last_receipt_no_date", String(100), nullable=True),
    Column("last_month_payment", Numeric(14, 2), nullable=True),
    Column("message", Text, nullable=True),
    # Incentives, Rebates & Subsidies
    Column("prompt_payment_discount", Numeric(14, 2), nullable=True),
    Column("load_factor_incentive", Numeric(14, 2), nullable=True),
    Column("incremental_consumption_rebate", Numeric(14, 2), nullable=True),
    Column("bulk_consumption_rebate", Numeric(14, 2), nullable=True),
    Column("tax_collection_at_source", Numeric(14, 2), nullable=True),
    Column("region_subsidy", Numeric(14, 2), nullable=True),
    Column("textile_subsidy", Numeric(14, 2), nullable=True),
    Column("govt_subsidy", Numeric(14, 2), nullable=True),
    # Timestamps
    Column(
        "created_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
    Column(
        "updated_at",
        TIMESTAMP(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    ),
    comment="Parsed bill data with 218 fields extracted from PDF",
)


# Export all tables
__all__ = [
    "metadata",
    "consumers",
    "bills",
    "jobs",
    "failure_logs",
    "bill_parsed_data",
]
