"""Field definitions for MSEDCL HT Industrial bill parsing.

Contains all 218 fields extracted from the bill template in exact order.
Each field has patterns for text matching and extraction.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Callable, Any


class FieldType(str, Enum):
    """Data types for bill fields."""

    STRING = "string"
    INTEGER = "integer"
    DECIMAL = "decimal"
    DATE = "date"
    BOOLEAN = "boolean"


@dataclass
class FieldDefinition:
    """Definition of a bill field for extraction.

    Attributes:
        index: Field position (0-217)
        name: Field name (snake_case for database)
        display_name: Original name from Excel
        field_type: Data type for parsing
        patterns: Regex patterns to locate field in text
        table_location: If in table, (table_name, row_hint, col_hint)
        required: Whether field is required for validation
        validation_fn: Optional custom validation function
    """

    index: int
    name: str
    display_name: str
    field_type: FieldType = FieldType.STRING
    patterns: List[str] = field(default_factory=list)
    table_location: Optional[tuple] = None
    required: bool = False
    validation_fn: Optional[Callable[[Any], bool]] = None


# All 218 fields in exact order from extracted_filed_vertical.xlsx
BILL_FIELDS: List[FieldDefinition] = [
    # Index 0-9: Header/Account Information
    FieldDefinition(
        index=0,
        name="bu",
        display_name="BU",
        patterns=[r"BU[:\s]*(\w+)", r"Business Unit[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=1,
        name="location_code",
        display_name="Location code",
        patterns=[r"Location [Cc]ode[:\s]*(\w+)", r"Loc\.?\s*[Cc]ode[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=2,
        name="consumer_name",
        display_name="Consumer Name",
        patterns=[r"Consumer Name[:\s]*(.+?)(?:\n|$)", r"Name[:\s]*(.+?)(?:\n|$)"],
        required=True,
    ),
    FieldDefinition(
        index=3,
        name="consumer_no",
        display_name="Consumer no",
        patterns=[r"Consumer [Nn]o\.?[:\s]*(\d+)", r"Consumer Number[:\s]*(\d+)"],
        required=True,
    ),
    FieldDefinition(
        index=4,
        name="consumer_address",
        display_name="Consumer address",
        patterns=[r"Consumer [Aa]ddress[:\s]*(.+?)(?=\n\w+:|$)"],
    ),
    FieldDefinition(
        index=5,
        name="installation_no",
        display_name="Installation No",
        patterns=[r"Installation [Nn]o\.?[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=6,
        name="billing_unit",
        display_name="Billing Unit",
        patterns=[r"Billing Unit[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=7,
        name="distribution_code",
        display_name="Distribution code",
        patterns=[r"Distribution [Cc]ode[:\s]*(\w+)", r"Dist\.?\s*[Cc]ode[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=8,
        name="feeder_no_name",
        display_name="Feeder No/Name",
        patterns=[r"Feeder [Nn]o\.?/?[Nn]ame[:\s]*(.+?)(?:\n|$)"],
    ),
    FieldDefinition(
        index=9,
        name="meter_serial_no",
        display_name="Meter Serial No",
        patterns=[r"Meter [Ss]erial [Nn]o\.?[:\s]*(\w+)", r"Meter [Ss]r\.?\s*[Nn]o\.?[:\s]*(\w+)"],
    ),

    # Index 10-19: Meter & Supply Information
    FieldDefinition(
        index=10,
        name="meter_make",
        display_name="Meter Make",
        patterns=[r"Meter Make[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=11,
        name="meter_owner",
        display_name="Meter Owner",
        patterns=[r"Meter Owner[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=12,
        name="load_type",
        display_name="Load Type",
        patterns=[r"Load Type[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=13,
        name="tariff_category",
        display_name="Tariff Category",
        patterns=[r"Tariff [Cc]ategory[:\s]*(.+?)(?:\n|$)", r"Category[:\s]*(.+?)(?:\n|$)"],
        required=True,
    ),
    FieldDefinition(
        index=14,
        name="tariff",
        display_name="Tariff",
        patterns=[r"Tariff[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=15,
        name="supply_type",
        display_name="Supply Type",
        patterns=[r"Supply Type[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=16,
        name="phase",
        display_name="Phase",
        patterns=[r"Phase[:\s]*(\d+)"],
    ),
    FieldDefinition(
        index=17,
        name="voltage",
        display_name="Voltage",
        patterns=[r"Voltage[:\s]*([\d.]+\s*[kK]?[vV]?)"],
    ),
    FieldDefinition(
        index=18,
        name="contracted_demand_kw",
        display_name="Contracted Demand(KW)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Contracted Demand\s*\(?KW\)?[:\s]*([\d.]+)", r"CD\s*\(?KW\)?[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=19,
        name="contracted_demand_kva",
        display_name="Contracted Demand(KVA)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Contracted Demand\s*\(?KVA\)?[:\s]*([\d.]+)", r"CD\s*\(?KVA\)?[:\s]*([\d.]+)"],
    ),

    # Index 20-29: Demand & Load Information
    FieldDefinition(
        index=20,
        name="connected_load",
        display_name="Connected Load",
        field_type=FieldType.DECIMAL,
        patterns=[r"Connected Load[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=21,
        name="supply_voltage_used_for_billing",
        display_name="Supply voltage used for billing",
        patterns=[r"Supply [Vv]oltage.+?[Bb]illing[:\s]*([\d.]+\s*[kK]?[vV]?)"],
    ),
    FieldDefinition(
        index=22,
        name="pt_ratio",
        display_name="PT Ratio",
        patterns=[r"PT [Rr]atio[:\s]*([\d.:]+)"],
    ),
    FieldDefinition(
        index=23,
        name="ct_ratio",
        display_name="CT Ratio",
        patterns=[r"CT [Rr]atio[:\s]*([\d.:]+)"],
    ),
    FieldDefinition(
        index=24,
        name="multiplication_factor",
        display_name="Multiplication factor",
        field_type=FieldType.DECIMAL,
        patterns=[r"Multiplication [Ff]actor[:\s]*([\d.]+)", r"MF[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=25,
        name="last_meter_change_date",
        display_name="Last Meter Change date",
        field_type=FieldType.DATE,
        patterns=[r"Last Meter [Cc]hange [Dd]ate[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
    ),
    FieldDefinition(
        index=26,
        name="meter_status",
        display_name="Meter Status",
        patterns=[r"Meter Status[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=27,
        name="assessment_demand",
        display_name="Assessment Demand",
        field_type=FieldType.DECIMAL,
        patterns=[r"Assessment Demand[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=28,
        name="sanctioned_load",
        display_name="Sanctioned Load",
        field_type=FieldType.DECIMAL,
        patterns=[r"Sanctioned Load[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=29,
        name="category",
        display_name="Category",
        patterns=[r"^Category[:\s]*(.+?)(?:\n|$)"],
    ),

    # Index 30-39: Billing Period & Reading Information
    FieldDefinition(
        index=30,
        name="bill_no",
        display_name="Bill No",
        patterns=[r"Bill [Nn]o\.?[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=31,
        name="bill_date",
        display_name="Bill Date",
        field_type=FieldType.DATE,
        patterns=[r"Bill [Dd]ate[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
        required=True,
    ),
    FieldDefinition(
        index=32,
        name="bill_month_year",
        display_name="Bill Month/Year",
        patterns=[r"Bill Month/?Year[:\s]*(\w+[-/]?\d{4})"],
    ),
    FieldDefinition(
        index=33,
        name="billing_period",
        display_name="Billing Period",
        patterns=[r"Billing Period[:\s]*(.+?)(?:\n|$)"],
    ),
    FieldDefinition(
        index=34,
        name="bill_type",
        display_name="Bill type",
        patterns=[r"Bill [Tt]ype[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=35,
        name="current_reading_date",
        display_name="Current Reading Date",
        field_type=FieldType.DATE,
        patterns=[r"Current [Rr]eading [Dd]ate[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
    ),
    FieldDefinition(
        index=36,
        name="previous_reading_date",
        display_name="Previous Reading Date",
        field_type=FieldType.DATE,
        patterns=[r"Previous [Rr]eading [Dd]ate[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
    ),
    FieldDefinition(
        index=37,
        name="no_of_days",
        display_name="No of Days",
        field_type=FieldType.INTEGER,
        patterns=[r"No\.?\s*of\s*[Dd]ays[:\s]*(\d+)", r"Days[:\s]*(\d+)"],
    ),
    FieldDefinition(
        index=38,
        name="reading_type",
        display_name="Reading Type",
        patterns=[r"Reading Type[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=39,
        name="adjustment_type",
        display_name="Adjustment Type",
        patterns=[r"Adjustment Type[:\s]*(\w+)"],
    ),

    # Index 40-49: KWH Readings
    FieldDefinition(
        index=40,
        name="current_kwh_reading",
        display_name="Current KWH Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Current KWH [Rr]eading[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=41,
        name="previous_kwh_reading",
        display_name="Previous KWH Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Previous KWH [Rr]eading[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=42,
        name="kwh_difference",
        display_name="KWH Difference",
        field_type=FieldType.DECIMAL,
        patterns=[r"KWH [Dd]ifference[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=43,
        name="kwh_consumption",
        display_name="KWH Consumption",
        field_type=FieldType.DECIMAL,
        patterns=[r"KWH [Cc]onsumption[:\s]*([\d.]+)", r"Total KWH[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=44,
        name="current_kvah_reading",
        display_name="Current KVAH Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Current KVAH [Rr]eading[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=45,
        name="previous_kvah_reading",
        display_name="Previous KVAH Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Previous KVAH [Rr]eading[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=46,
        name="kvah_difference",
        display_name="KVAH Difference",
        field_type=FieldType.DECIMAL,
        patterns=[r"KVAH [Dd]ifference[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=47,
        name="kvah_consumption",
        display_name="KVAH Consumption",
        field_type=FieldType.DECIMAL,
        patterns=[r"KVAH [Cc]onsumption[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=48,
        name="current_kvarh_lag_reading",
        display_name="Current KVARH-Lag Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Current KVARH[-\s]?Lag [Rr]eading[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=49,
        name="previous_kvarh_lag_reading",
        display_name="Previous KVARH-Lag Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Previous KVARH[-\s]?Lag [Rr]eading[:\s]*([\d.]+)"],
    ),

    # Index 50-59: KVARH & Demand Readings
    FieldDefinition(
        index=50,
        name="kvarh_lag_difference",
        display_name="KVARH-Lag Difference",
        field_type=FieldType.DECIMAL,
        patterns=[r"KVARH[-\s]?Lag [Dd]ifference[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=51,
        name="kvarh_lag_consumption",
        display_name="KVARH-Lag Consumption",
        field_type=FieldType.DECIMAL,
        patterns=[r"KVARH[-\s]?Lag [Cc]onsumption[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=52,
        name="current_kvarh_lead_reading",
        display_name="Current KVARH-Lead Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Current KVARH[-\s]?Lead [Rr]eading[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=53,
        name="previous_kvarh_lead_reading",
        display_name="Previous KVARH-Lead Reading",
        field_type=FieldType.DECIMAL,
        patterns=[r"Previous KVARH[-\s]?Lead [Rr]eading[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=54,
        name="kvarh_lead_difference",
        display_name="KVARH-Lead Difference",
        field_type=FieldType.DECIMAL,
        patterns=[r"KVARH[-\s]?Lead [Dd]ifference[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=55,
        name="kvarh_lead_consumption",
        display_name="KVARH-Lead Consumption",
        field_type=FieldType.DECIMAL,
        patterns=[r"KVARH[-\s]?Lead [Cc]onsumption[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=56,
        name="current_rmd",
        display_name="Current RMD",
        field_type=FieldType.DECIMAL,
        patterns=[r"Current RMD[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=57,
        name="previous_rmd",
        display_name="Previous RMD",
        field_type=FieldType.DECIMAL,
        patterns=[r"Previous RMD[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=58,
        name="rmd_reset_count",
        display_name="RMD Reset Count",
        field_type=FieldType.INTEGER,
        patterns=[r"RMD [Rr]eset [Cc]ount[:\s]*(\d+)"],
    ),
    FieldDefinition(
        index=59,
        name="recorded_demand_kw",
        display_name="Recorded Demand(KW)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Recorded Demand\s*\(?KW\)?[:\s]*([\d.]+)"],
    ),

    # Index 60-69: Demand & Power Factor
    FieldDefinition(
        index=60,
        name="recorded_demand_kva",
        display_name="Recorded Demand(KVA)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Recorded Demand\s*\(?KVA\)?[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=61,
        name="billing_demand_kw",
        display_name="Billing Demand(KW)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Billing Demand\s*\(?KW\)?[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=62,
        name="billing_demand_kva",
        display_name="Billing Demand(KVA)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Billing Demand\s*\(?KVA\)?[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=63,
        name="average_power_factor",
        display_name="Average Power factor",
        field_type=FieldType.DECIMAL,
        patterns=[r"Average Power [Ff]actor[:\s]*([\d.]+)", r"Avg\.?\s*PF[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=64,
        name="highest_demand_during_year",
        display_name="Highest Demand during year",
        field_type=FieldType.DECIMAL,
        patterns=[r"Highest Demand.+?[Yy]ear[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=65,
        name="load_factor",
        display_name="Load Factor",
        field_type=FieldType.DECIMAL,
        patterns=[r"Load Factor[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=66,
        name="exceeding_demand_kw",
        display_name="Exceeding Demand(KW)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Exceeding Demand\s*\(?KW\)?[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=67,
        name="exceeding_demand_kva",
        display_name="Exceeding Demand(KVA)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Exceeding Demand\s*\(?KVA\)?[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=68,
        name="excess_demand_kw",
        display_name="Excess Demand(KW)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Excess Demand\s*\(?KW\)?[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=69,
        name="excess_demand_kva",
        display_name="Excess Demand(KVA)",
        field_type=FieldType.DECIMAL,
        patterns=[r"Excess Demand\s*\(?KVA\)?[:\s]*([\d.]+)"],
    ),

    # Index 70-79: TOD/TOU Readings
    FieldDefinition(
        index=70,
        name="tod_kwh_0000_0600",
        display_name="TOD KWH 0000-0600",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KWH 0000[-\s]?0600[:\s]*([\d.]+)", r"Zone[- ]?1.*?KWH[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=71,
        name="tod_kwh_0600_0900",
        display_name="TOD KWH 0600-0900",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KWH 0600[-\s]?0900[:\s]*([\d.]+)", r"Zone[- ]?2.*?KWH[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=72,
        name="tod_kwh_0900_1200",
        display_name="TOD KWH 0900-1200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KWH 0900[-\s]?1200[:\s]*([\d.]+)", r"Zone[- ]?3.*?KWH[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=73,
        name="tod_kwh_1200_1800",
        display_name="TOD KWH 1200-1800",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KWH 1200[-\s]?1800[:\s]*([\d.]+)", r"Zone[- ]?4.*?KWH[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=74,
        name="tod_kwh_1800_2200",
        display_name="TOD KWH 1800-2200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KWH 1800[-\s]?2200[:\s]*([\d.]+)", r"Zone[- ]?5.*?KWH[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=75,
        name="tod_kwh_2200_2400",
        display_name="TOD KWH 2200-2400",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KWH 2200[-\s]?2400[:\s]*([\d.]+)", r"Zone[- ]?6.*?KWH[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=76,
        name="tod_kw_0000_0600",
        display_name="TOD KW 0000-0600",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KW 0000[-\s]?0600[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=77,
        name="tod_kw_0600_0900",
        display_name="TOD KW 0600-0900",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KW 0600[-\s]?0900[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=78,
        name="tod_kw_0900_1200",
        display_name="TOD KW 0900-1200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KW 0900[-\s]?1200[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=79,
        name="tod_kw_1200_1800",
        display_name="TOD KW 1200-1800",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KW 1200[-\s]?1800[:\s]*([\d.]+)"],
    ),

    # Index 80-89: TOD KW & KVAH
    FieldDefinition(
        index=80,
        name="tod_kw_1800_2200",
        display_name="TOD KW 1800-2200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KW 1800[-\s]?2200[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=81,
        name="tod_kw_2200_2400",
        display_name="TOD KW 2200-2400",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KW 2200[-\s]?2400[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=82,
        name="tod_kvah_0000_0600",
        display_name="TOD KVAH 0000-0600",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVAH 0000[-\s]?0600[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=83,
        name="tod_kvah_0600_0900",
        display_name="TOD KVAH 0600-0900",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVAH 0600[-\s]?0900[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=84,
        name="tod_kvah_0900_1200",
        display_name="TOD KVAH 0900-1200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVAH 0900[-\s]?1200[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=85,
        name="tod_kvah_1200_1800",
        display_name="TOD KVAH 1200-1800",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVAH 1200[-\s]?1800[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=86,
        name="tod_kvah_1800_2200",
        display_name="TOD KVAH 1800-2200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVAH 1800[-\s]?2200[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=87,
        name="tod_kvah_2200_2400",
        display_name="TOD KVAH 2200-2400",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVAH 2200[-\s]?2400[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=88,
        name="tod_kva_0000_0600",
        display_name="TOD KVA 0000-0600",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVA 0000[-\s]?0600[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=89,
        name="tod_kva_0600_0900",
        display_name="TOD KVA 0600-0900",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVA 0600[-\s]?0900[:\s]*([\d.]+)"],
    ),

    # Index 90-99: TOD KVA & Energy Charges
    FieldDefinition(
        index=90,
        name="tod_kva_0900_1200",
        display_name="TOD KVA 0900-1200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVA 0900[-\s]?1200[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=91,
        name="tod_kva_1200_1800",
        display_name="TOD KVA 1200-1800",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVA 1200[-\s]?1800[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=92,
        name="tod_kva_1800_2200",
        display_name="TOD KVA 1800-2200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVA 1800[-\s]?2200[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=93,
        name="tod_kva_2200_2400",
        display_name="TOD KVA 2200-2400",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD KVA 2200[-\s]?2400[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=94,
        name="energy_charge_rate",
        display_name="Energy Charge Rate",
        field_type=FieldType.DECIMAL,
        patterns=[r"Energy Charge Rate[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=95,
        name="energy_charges",
        display_name="Energy Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Energy Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=96,
        name="demand_charge_rate",
        display_name="Demand Charge Rate",
        field_type=FieldType.DECIMAL,
        patterns=[r"Demand Charge Rate[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=97,
        name="demand_charges",
        display_name="Demand Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Demand Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=98,
        name="fca_rate",
        display_name="FCA Rate",
        field_type=FieldType.DECIMAL,
        patterns=[r"FCA Rate[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=99,
        name="fca_charges",
        display_name="FCA Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"FCA Charges[:\s]*([\d,.]+)", r"Fuel Cost Adj.*?[:\s]*([\d,.]+)"],
    ),

    # Index 100-109: FAC & Various Charges
    FieldDefinition(
        index=100,
        name="fac_rate",
        display_name="FAC Rate",
        field_type=FieldType.DECIMAL,
        patterns=[r"FAC Rate[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=101,
        name="fac_charges",
        display_name="FAC Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"FAC Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=102,
        name="electricity_duty_rate",
        display_name="Electricity Duty Rate",
        field_type=FieldType.DECIMAL,
        patterns=[r"Electricity Duty Rate[:\s]*([\d.]+)", r"ED Rate[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=103,
        name="electricity_duty",
        display_name="Electricity Duty",
        field_type=FieldType.DECIMAL,
        patterns=[r"Electricity Duty[:\s]*([\d,.]+)", r"^ED[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=104,
        name="tax_on_sale",
        display_name="Tax On Sale",
        field_type=FieldType.DECIMAL,
        patterns=[r"Tax [Oo]n Sale[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=105,
        name="wheeling_charges",
        display_name="Wheeling Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Wheeling Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=106,
        name="reliability_charges",
        display_name="Reliability Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Reliability Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=107,
        name="pf_penalty",
        display_name="PF Penalty",
        field_type=FieldType.DECIMAL,
        patterns=[r"PF Penalty[:\s]*([\d,.]+)", r"Power Factor Penalty[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=108,
        name="pf_incentive",
        display_name="PF Incentive",
        field_type=FieldType.DECIMAL,
        patterns=[r"PF Incentive[:\s]*([\d,.]+)", r"Power Factor Incentive[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=109,
        name="excess_demand_charges",
        display_name="Excess Demand Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Excess Demand Charges[:\s]*([\d,.]+)"],
    ),

    # Index 110-119: Various Charges & Adjustments
    FieldDefinition(
        index=110,
        name="incremental_consumption_incentive",
        display_name="Incremental Consumption Incentive",
        field_type=FieldType.DECIMAL,
        patterns=[r"Incremental Consumption Incentive[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=111,
        name="tod_tariff_benefit",
        display_name="TOD Tariff Benefit",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Tariff Benefit[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=112,
        name="load_factor_incentive",
        display_name="Load Factor Incentive",
        field_type=FieldType.DECIMAL,
        patterns=[r"Load Factor Incentive[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=113,
        name="night_hours_incentive",
        display_name="Night Hours Incentive",
        field_type=FieldType.DECIMAL,
        patterns=[r"Night Hours Incentive[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=114,
        name="other_incentives",
        display_name="Other Incentives",
        field_type=FieldType.DECIMAL,
        patterns=[r"Other Incentives[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=115,
        name="lpsc_rate",
        display_name="LPSC Rate",
        field_type=FieldType.DECIMAL,
        patterns=[r"LPSC Rate[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=116,
        name="lpsc_charges",
        display_name="LPSC Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"LPSC Charges[:\s]*([\d,.]+)", r"Late Payment Surcharge[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=117,
        name="interest_on_security_deposit",
        display_name="Interest on Security Deposit",
        field_type=FieldType.DECIMAL,
        patterns=[r"Interest on Security Deposit[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=118,
        name="meter_rent",
        display_name="Meter Rent",
        field_type=FieldType.DECIMAL,
        patterns=[r"Meter Rent[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=119,
        name="dps_grace_days",
        display_name="DPS Grace Days",
        field_type=FieldType.INTEGER,
        patterns=[r"DPS Grace Days[:\s]*(\d+)"],
    ),

    # Index 120-129: Charges & Arrears
    FieldDefinition(
        index=120,
        name="prompt_payment_discount",
        display_name="Prompt Payment Discount",
        field_type=FieldType.DECIMAL,
        patterns=[r"Prompt Payment Discount[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=121,
        name="minimum_charges",
        display_name="Minimum Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Minimum Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=122,
        name="cgst",
        display_name="CGST",
        field_type=FieldType.DECIMAL,
        patterns=[r"CGST[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=123,
        name="sgst",
        display_name="SGST",
        field_type=FieldType.DECIMAL,
        patterns=[r"SGST[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=124,
        name="igst",
        display_name="IGST",
        field_type=FieldType.DECIMAL,
        patterns=[r"IGST[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=125,
        name="tds",
        display_name="TDS",
        field_type=FieldType.DECIMAL,
        patterns=[r"TDS[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=126,
        name="previous_balance_bf",
        display_name="Previous Balance B/F",
        field_type=FieldType.DECIMAL,
        patterns=[r"Previous Balance.*?B/?F[:\s]*([\d,.]+)", r"Balance B/?F[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=127,
        name="arrears",
        display_name="Arrears",
        field_type=FieldType.DECIMAL,
        patterns=[r"Arrears[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=128,
        name="installment",
        display_name="Installment",
        field_type=FieldType.DECIMAL,
        patterns=[r"Installment[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=129,
        name="other_charges",
        display_name="Other Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Other Charges[:\s]*([\d,.]+)"],
    ),

    # Index 130-139: Adjustments & Totals
    FieldDefinition(
        index=130,
        name="adjustments",
        display_name="Adjustments",
        field_type=FieldType.DECIMAL,
        patterns=[r"Adjustments[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=131,
        name="receipt_adjustment",
        display_name="Receipt Adjustment",
        field_type=FieldType.DECIMAL,
        patterns=[r"Receipt Adjustment[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=132,
        name="credit_adjustment",
        display_name="Credit Adjustment",
        field_type=FieldType.DECIMAL,
        patterns=[r"Credit Adjustment[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=133,
        name="debit_adjustment",
        display_name="Debit Adjustment",
        field_type=FieldType.DECIMAL,
        patterns=[r"Debit Adjustment[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=134,
        name="rebate",
        display_name="Rebate",
        field_type=FieldType.DECIMAL,
        patterns=[r"Rebate[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=135,
        name="subsidy",
        display_name="Subsidy",
        field_type=FieldType.DECIMAL,
        patterns=[r"Subsidy[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=136,
        name="govt_subsidy",
        display_name="Govt. Subsidy",
        field_type=FieldType.DECIMAL,
        patterns=[r"Govt\.?\s*Subsidy[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=137,
        name="agriculture_subsidy",
        display_name="Agriculture Subsidy",
        field_type=FieldType.DECIMAL,
        patterns=[r"Agriculture Subsidy[:\s]*([\d,.]+)", r"Agri\.?\s*Subsidy[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=138,
        name="current_bill_amount",
        display_name="Current Bill Amount",
        field_type=FieldType.DECIMAL,
        patterns=[r"Current Bill Amount[:\s]*([\d,.]+)"],
        required=True,
    ),
    FieldDefinition(
        index=139,
        name="total_amount_payable",
        display_name="Total Amount Payable",
        field_type=FieldType.DECIMAL,
        patterns=[r"Total Amount Payable[:\s]*([\d,.]+)", r"Net Payable[:\s]*([\d,.]+)"],
        required=True,
    ),

    # Index 140-149: Due Dates & Payment
    FieldDefinition(
        index=140,
        name="due_date",
        display_name="Due Date",
        field_type=FieldType.DATE,
        patterns=[r"Due Date[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
        required=True,
    ),
    FieldDefinition(
        index=141,
        name="last_payment_date",
        display_name="Last Payment Date",
        field_type=FieldType.DATE,
        patterns=[r"Last Payment Date[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
    ),
    FieldDefinition(
        index=142,
        name="last_payment_amount",
        display_name="Last Payment Amount",
        field_type=FieldType.DECIMAL,
        patterns=[r"Last Payment Amount[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=143,
        name="amount_after_due_date",
        display_name="Amount After Due Date",
        field_type=FieldType.DECIMAL,
        patterns=[r"Amount After Due Date[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=144,
        name="delay_payment_charges",
        display_name="Delay Payment Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Delay Payment Charges[:\s]*([\d,.]+)", r"DPC[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=145,
        name="disconnection_date",
        display_name="Disconnection Date",
        field_type=FieldType.DATE,
        patterns=[r"Disconnection Date[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
    ),
    FieldDefinition(
        index=146,
        name="security_deposit",
        display_name="Security Deposit",
        field_type=FieldType.DECIMAL,
        patterns=[r"Security Deposit[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=147,
        name="security_deposit_held",
        display_name="Security Deposit Held",
        field_type=FieldType.DECIMAL,
        patterns=[r"Security Deposit Held[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=148,
        name="avg_kwh_per_day",
        display_name="Avg KWH per day",
        field_type=FieldType.DECIMAL,
        patterns=[r"Avg\.?\s*KWH.*?[Dd]ay[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=149,
        name="avg_bill_amount",
        display_name="Avg Bill Amount",
        field_type=FieldType.DECIMAL,
        patterns=[r"Avg\.?\s*Bill Amount[:\s]*([\d,.]+)"],
    ),

    # Index 150-159: Additional Fields
    FieldDefinition(
        index=150,
        name="sanctioned_hp",
        display_name="Sanctioned HP",
        field_type=FieldType.DECIMAL,
        patterns=[r"Sanctioned HP[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=151,
        name="running_hp",
        display_name="Running HP",
        field_type=FieldType.DECIMAL,
        patterns=[r"Running HP[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=152,
        name="transformer_capacity",
        display_name="Transformer Capacity",
        field_type=FieldType.DECIMAL,
        patterns=[r"Transformer Capacity[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=153,
        name="capacitor_installed",
        display_name="Capacitor Installed",
        field_type=FieldType.DECIMAL,
        patterns=[r"Capacitor Installed[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=154,
        name="line_losses",
        display_name="Line Losses",
        field_type=FieldType.DECIMAL,
        patterns=[r"Line Losses[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=155,
        name="distribution_loss_charges",
        display_name="Distribution Loss Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Distribution Loss Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=156,
        name="cross_subsidy_surcharge",
        display_name="Cross Subsidy Surcharge",
        field_type=FieldType.DECIMAL,
        patterns=[r"Cross Subsidy Surcharge[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=157,
        name="transmission_charges",
        display_name="Transmission Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Transmission Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=158,
        name="scheduling_charges",
        display_name="Scheduling Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Scheduling Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=159,
        name="reactive_energy_charges",
        display_name="Reactive Energy Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Reactive Energy Charges[:\s]*([\d,.]+)"],
    ),

    # Index 160-169: Regulatory & Additional Charges
    FieldDefinition(
        index=160,
        name="voltage_surcharge",
        display_name="Voltage Surcharge",
        field_type=FieldType.DECIMAL,
        patterns=[r"Voltage Surcharge[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=161,
        name="voltage_rebate",
        display_name="Voltage Rebate",
        field_type=FieldType.DECIMAL,
        patterns=[r"Voltage Rebate[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=162,
        name="standby_charges",
        display_name="Standby Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Standby Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=163,
        name="banking_charges",
        display_name="Banking Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Banking Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=164,
        name="green_energy_charges",
        display_name="Green Energy Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Green Energy Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=165,
        name="renewable_purchase_obligation",
        display_name="Renewable Purchase Obligation",
        field_type=FieldType.DECIMAL,
        patterns=[r"Renewable Purchase Obligation[:\s]*([\d,.]+)", r"RPO[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=166,
        name="stranded_cost",
        display_name="Stranded Cost",
        field_type=FieldType.DECIMAL,
        patterns=[r"Stranded Cost[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=167,
        name="parallel_operation_charges",
        display_name="Parallel Operation Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Parallel Operation Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=168,
        name="fppca_rate",
        display_name="FPPCA Rate",
        field_type=FieldType.DECIMAL,
        patterns=[r"FPPCA Rate[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=169,
        name="fppca_charges",
        display_name="FPPCA Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"FPPCA Charges[:\s]*([\d,.]+)"],
    ),

    # Index 170-179: TOD Charges
    FieldDefinition(
        index=170,
        name="tod_energy_charge_0000_0600",
        display_name="TOD Energy Charge 0000-0600",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Energy Charge 0000[-\s]?0600[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=171,
        name="tod_energy_charge_0600_0900",
        display_name="TOD Energy Charge 0600-0900",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Energy Charge 0600[-\s]?0900[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=172,
        name="tod_energy_charge_0900_1200",
        display_name="TOD Energy Charge 0900-1200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Energy Charge 0900[-\s]?1200[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=173,
        name="tod_energy_charge_1200_1800",
        display_name="TOD Energy Charge 1200-1800",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Energy Charge 1200[-\s]?1800[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=174,
        name="tod_energy_charge_1800_2200",
        display_name="TOD Energy Charge 1800-2200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Energy Charge 1800[-\s]?2200[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=175,
        name="tod_energy_charge_2200_2400",
        display_name="TOD Energy Charge 2200-2400",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Energy Charge 2200[-\s]?2400[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=176,
        name="tod_demand_charge_0000_0600",
        display_name="TOD Demand Charge 0000-0600",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Demand Charge 0000[-\s]?0600[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=177,
        name="tod_demand_charge_0600_0900",
        display_name="TOD Demand Charge 0600-0900",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Demand Charge 0600[-\s]?0900[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=178,
        name="tod_demand_charge_0900_1200",
        display_name="TOD Demand Charge 0900-1200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Demand Charge 0900[-\s]?1200[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=179,
        name="tod_demand_charge_1200_1800",
        display_name="TOD Demand Charge 1200-1800",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Demand Charge 1200[-\s]?1800[:\s]*([\d,.]+)"],
    ),

    # Index 180-189: TOD Demand Charges & Misc
    FieldDefinition(
        index=180,
        name="tod_demand_charge_1800_2200",
        display_name="TOD Demand Charge 1800-2200",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Demand Charge 1800[-\s]?2200[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=181,
        name="tod_demand_charge_2200_2400",
        display_name="TOD Demand Charge 2200-2400",
        field_type=FieldType.DECIMAL,
        patterns=[r"TOD Demand Charge 2200[-\s]?2400[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=182,
        name="additional_supply_charges",
        display_name="Additional Supply Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Additional Supply Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=183,
        name="temporary_connection_charges",
        display_name="Temporary Connection Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Temporary Connection Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=184,
        name="govt_levy",
        display_name="Govt Levy",
        field_type=FieldType.DECIMAL,
        patterns=[r"Govt\.?\s*Levy[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=185,
        name="regulatory_asset_charge",
        display_name="Regulatory Asset Charge",
        field_type=FieldType.DECIMAL,
        patterns=[r"Regulatory Asset Charge[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=186,
        name="consumer_welfare_fund",
        display_name="Consumer Welfare Fund",
        field_type=FieldType.DECIMAL,
        patterns=[r"Consumer Welfare Fund[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=187,
        name="pension_trust_contribution",
        display_name="Pension Trust Contribution",
        field_type=FieldType.DECIMAL,
        patterns=[r"Pension Trust Contribution[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=188,
        name="gratuity_contribution",
        display_name="Gratuity Contribution",
        field_type=FieldType.DECIMAL,
        patterns=[r"Gratuity Contribution[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=189,
        name="service_line_rental",
        display_name="Service Line Rental",
        field_type=FieldType.DECIMAL,
        patterns=[r"Service Line Rental[:\s]*([\d,.]+)"],
    ),

    # Index 190-199: Misc Charges & Collections
    FieldDefinition(
        index=190,
        name="transformer_maintenance",
        display_name="Transformer Maintenance",
        field_type=FieldType.DECIMAL,
        patterns=[r"Transformer Maintenance[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=191,
        name="load_survey_charges",
        display_name="Load Survey Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Load Survey Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=192,
        name="theft_penalty",
        display_name="Theft Penalty",
        field_type=FieldType.DECIMAL,
        patterns=[r"Theft Penalty[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=193,
        name="unauthorized_load_penalty",
        display_name="Unauthorized Load Penalty",
        field_type=FieldType.DECIMAL,
        patterns=[r"Unauthorized Load Penalty[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=194,
        name="meter_testing_charges",
        display_name="Meter Testing Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Meter Testing Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=195,
        name="reconnection_charges",
        display_name="Reconnection Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Reconnection Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=196,
        name="application_fee",
        display_name="Application Fee",
        field_type=FieldType.DECIMAL,
        patterns=[r"Application Fee[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=197,
        name="supervision_charges",
        display_name="Supervision Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Supervision Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=198,
        name="inspection_charges",
        display_name="Inspection Charges",
        field_type=FieldType.DECIMAL,
        patterns=[r"Inspection Charges[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=199,
        name="development_surcharge",
        display_name="Development Surcharge",
        field_type=FieldType.DECIMAL,
        patterns=[r"Development Surcharge[:\s]*([\d,.]+)"],
    ),

    # Index 200-209: Additional Fields
    FieldDefinition(
        index=200,
        name="infra_development_fund",
        display_name="Infra Development Fund",
        field_type=FieldType.DECIMAL,
        patterns=[r"Infra Development Fund[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=201,
        name="rural_electrification_cess",
        display_name="Rural Electrification Cess",
        field_type=FieldType.DECIMAL,
        patterns=[r"Rural Electrification Cess[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=202,
        name="cess_on_energy",
        display_name="Cess on Energy",
        field_type=FieldType.DECIMAL,
        patterns=[r"Cess on Energy[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=203,
        name="income_tax_surcharge",
        display_name="Income Tax Surcharge",
        field_type=FieldType.DECIMAL,
        patterns=[r"Income Tax Surcharge[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=204,
        name="franchise_fee",
        display_name="Franchise Fee",
        field_type=FieldType.DECIMAL,
        patterns=[r"Franchise Fee[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=205,
        name="supply_franchise_margin",
        display_name="Supply Franchise Margin",
        field_type=FieldType.DECIMAL,
        patterns=[r"Supply Franchise Margin[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=206,
        name="input_franchise_margin",
        display_name="Input Franchise Margin",
        field_type=FieldType.DECIMAL,
        patterns=[r"Input Franchise Margin[:\s]*([\d,.]+)"],
    ),
    FieldDefinition(
        index=207,
        name="current_rmd_kva",
        display_name="Current RMD KVA",
        field_type=FieldType.DECIMAL,
        patterns=[r"Current RMD.*?KVA[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=208,
        name="previous_rmd_kva",
        display_name="Previous RMD KVA",
        field_type=FieldType.DECIMAL,
        patterns=[r"Previous RMD.*?KVA[:\s]*([\d.]+)"],
    ),
    FieldDefinition(
        index=209,
        name="rmd_reset_count_kva",
        display_name="RMD Reset Count KVA",
        field_type=FieldType.INTEGER,
        patterns=[r"RMD Reset Count.*?KVA[:\s]*(\d+)"],
    ),

    # Index 210-217: Final Fields
    FieldDefinition(
        index=210,
        name="contract_period",
        display_name="Contract Period",
        patterns=[r"Contract Period[:\s]*(.+?)(?:\n|$)"],
    ),
    FieldDefinition(
        index=211,
        name="agreement_no",
        display_name="Agreement No",
        patterns=[r"Agreement [Nn]o\.?[:\s]*(\w+)"],
    ),
    FieldDefinition(
        index=212,
        name="supply_start_date",
        display_name="Supply Start Date",
        field_type=FieldType.DATE,
        patterns=[r"Supply Start Date[:\s]*(\d{2}[-/]\d{2}[-/]\d{4})"],
    ),
    FieldDefinition(
        index=213,
        name="office_address",
        display_name="Office Address",
        patterns=[r"Office Address[:\s]*(.+?)(?=\n\w+:|$)"],
    ),
    FieldDefinition(
        index=214,
        name="office_phone",
        display_name="Office Phone",
        patterns=[r"Office Phone[:\s]*([\d\s-]+)"],
    ),
    FieldDefinition(
        index=215,
        name="helpline_no",
        display_name="Helpline No",
        patterns=[r"Helpline [Nn]o\.?[:\s]*([\d\s-]+)"],
    ),
    FieldDefinition(
        index=216,
        name="email_id",
        display_name="Email ID",
        patterns=[r"Email.*?ID[:\s]*([\w.@]+)"],
    ),
    FieldDefinition(
        index=217,
        name="remarks",
        display_name="Remarks",
        patterns=[r"Remarks[:\s]*(.+?)(?:\n\n|$)"],
    ),
]

# Create lookup dictionaries for fast access
FIELD_BY_NAME = {f.name: f for f in BILL_FIELDS}
FIELD_BY_INDEX = {f.index: f for f in BILL_FIELDS}
REQUIRED_FIELDS = [f for f in BILL_FIELDS if f.required]

# Export field names in order (for CSV header)
FIELD_NAMES_ORDERED = [f.name for f in BILL_FIELDS]
DISPLAY_NAMES_ORDERED = [f.display_name for f in BILL_FIELDS]
