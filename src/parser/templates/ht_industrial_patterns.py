"""Generalized field extraction patterns for HT Industrial bills.

Supports all MSEDCL circles (DHULE, JALGAON, NASHIK, etc.) with flexible
pattern matching that adapts to format variations across regions.

Based on actual text structure from pdfplumber extraction.
"""

import re
from typing import Any, Dict, List, Optional, Tuple


def extract_value_after(text: str, label: str, end_markers: List[str] = None) -> Optional[str]:
    """Extract value that appears after a label.

    Args:
        text: Full text to search
        label: Label to find
        end_markers: Optional list of strings that mark end of value

    Returns:
        Extracted value or None
    """
    if label not in text:
        return None

    idx = text.find(label)
    if idx == -1:
        return None

    # Start after label
    start = idx + len(label)

    # Skip any : or whitespace
    while start < len(text) and text[start] in ": \t":
        start += 1

    # Find end of value
    end = start
    if end_markers:
        min_end = len(text)
        for marker in end_markers:
            marker_idx = text.find(marker, start)
            if marker_idx != -1 and marker_idx < min_end:
                min_end = marker_idx
        end = min_end
    else:
        # Default: end at newline
        newline_idx = text.find("\n", start)
        end = newline_idx if newline_idx != -1 else len(text)

    value = text[start:end].strip()
    return value if value else None


def extract_with_regex(text: str, pattern: str, group: int = 1) -> Optional[str]:
    """Extract value using regex pattern.

    Args:
        text: Full text to search
        pattern: Regex pattern with capture group
        group: Which group to extract (default: 1)

    Returns:
        Captured group or None
    """
    try:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            return match.group(group).strip()
    except (re.error, IndexError):
        pass
    return None


def extract_all_matches(text: str, pattern: str) -> List[str]:
    """Extract all matches of a pattern.

    Args:
        text: Full text to search
        pattern: Regex pattern with capture group

    Returns:
        List of all captured groups
    """
    try:
        return re.findall(pattern, text, re.IGNORECASE | re.MULTILINE)
    except re.error:
        return []


def clean_number(value: str) -> Optional[str]:
    """Clean numeric value (remove commas, handle negatives)."""
    if not value:
        return None
    # Remove commas
    cleaned = value.replace(",", "").strip()
    # Handle "- " prefix for negatives
    cleaned = cleaned.replace("- ", "-")
    # If the value is just a dash or empty, return None
    if cleaned in ("-", "", "–", "—"):
        return None
    return cleaned


def extract_all_fields(text: str, tables_text: str = "") -> Dict[str, Any]:
    """Extract all 217+ fields from HT Industrial bill.

    Generalized for all MSEDCL circles with flexible pattern matching.

    Args:
        text: Raw text from PDF
        tables_text: Additional text from tables (optional)

    Returns:
        Dictionary of field_name -> value
    """
    combined = text + "\n" + (tables_text or "")
    fields = {}

    # =========================================================================
    # SECTION 1: CONSUMER DETAILS (Fields 1-29)
    # =========================================================================

    # Consumer Name - multiple formats
    fields["consumer_name"] = (
        extract_with_regex(combined, r"Consumer Name\s*:\s*(.+?)(?:\n|DUE|BILL)") or
        extract_with_regex(combined, r"Name\s*:\s*(.+?)(?:\n|$)")
    )

    # Consumer Number
    fields["consumer_no"] = extract_with_regex(combined, r"Consumer No\.?\s*:\s*(\d+)")

    # Address - multi-line support
    address_match = re.search(
        r"Address\s*:\s*(.+?)(?=\s*(?:IF PAID|Village|Pin\s*Code|\n[A-Z][a-z]+\s*:))",
        combined, re.DOTALL
    )
    if address_match:
        addr = address_match.group(1).strip()
        addr = re.sub(r"\s*\n\s*", "\n", addr)  # Clean whitespace around newlines
        addr = re.sub(r",\s*$", "", addr)       # Remove trailing comma
        fields["address"] = addr.strip()

    # Village & Pin Code
    fields["village"] = extract_with_regex(combined, r"Village\s*:\s*(.+?)(?:\s*Pin|\n)")
    fields["pincode"] = extract_with_regex(combined, r"Pin\s*Code\s*:\s*(\d{6})")

    # Contact Details
    fields["email_id"] = extract_with_regex(combined, r"Email\s*:\s*(\S+@\S+)")
    fields["mobile_no"] = extract_with_regex(combined, r"Mobile\s*No\.?\s*:\s*([\d\*]+)")

    # Activity
    fields["activity"] = extract_with_regex(combined, r"Activity\s*:\s*(.+?)(?:\n|$)")

    # Meter Details
    fields["meter_no"] = extract_with_regex(combined, r"Meter\s*No\s*:\s*(.+?)(?:\n|$)")

    # Load Details
    fields["sanctioned_load_kw"] = extract_with_regex(
        combined, r"Sanctioned\s*Load\s*\(?KW\)?\s*:\s*([\d.]+)"
    )
    fields["connected_load_kw"] = extract_with_regex(
        combined, r"Connected\s*Load\s*\(?KW\)?\s*:\s*([\d.]+)"
    )
    fields["contract_demand_kva"] = extract_with_regex(
        combined, r"Contract\s*Demand\s*\(?KVA\)?\s*:\s*([\d.]+)"
    )

    # Contract Demand Percentages (40%, 50%, 60%)
    if fields.get("contract_demand_kva"):
        try:
            cd = float(fields["contract_demand_kva"])
            fields["con_demand_40_percent"] = str(round(cd * 0.40, 2))
            fields["con_demand_50_percent"] = str(round(cd * 0.50, 2))
            fields["con_demand_60_percent"] = str(round(cd * 0.60, 2))
        except (ValueError, TypeError):
            pass

    # Tariff Information
    fields["tariff"] = (
        extract_with_regex(combined, r"Tariff\s*:\s*(\d+\s*HT[-\s]?I\s*[A-Z]?)") or
        extract_with_regex(combined, r"Tariff\s*:\s*(.+?)(?:\n|$)")
    )

    # Category from "New Tariff" line
    category_match = re.search(r"(?:New\s+)?Tariff\s*:\s*(HT[-\s]?I\s*[A-Z]?)", combined, re.IGNORECASE)
    if category_match:
        fields["category"] = category_match.group(1).strip()
    elif "HT-I A" in combined:
        fields["category"] = "HT-I A"

    # Seasonal Flag
    seasonal_match = re.search(r"Seasonal\s*:\s*(\w+)?", combined)
    if seasonal_match:
        fields["seasonal"] = seasonal_match.group(1) if seasonal_match.group(1) else None

    # Urban/Rural
    fields["urban_rural_flag"] = extract_with_regex(combined, r"Urban/Rural\s*:\s*(\w+)")

    # Express Feeder
    fields["express_feeder_flag"] = extract_with_regex(combined, r"Express\s*Feeder\s*:\s*(\w+)")

    # Feeder Voltage
    fields["feeder_voltage_kv"] = extract_with_regex(combined, r"Feeder\s*Voltage\s*\(?KV\)?\s*:\s*(\d+)")

    # DTC
    fields["dtc"] = extract_with_regex(combined, r"DTC\s*:\s*(.+?)(?:\n|$)")

    # PC-MR-ROUTE-SEQ
    fields["pc_mr_route_seq"] = extract_with_regex(combined, r"PC[-\s]?MR[-\s]?ROUTE[-\s]?SEQ\s*:\s*(.+?)(?:\n|$)")

    # BU and PC
    fields["bu"] = extract_with_regex(combined, r"\bBU\s*:\s*(\w+)")
    fields["pc"] = extract_with_regex(combined, r"\bPC\s*:\s*(\w+)")

    # Date of Connection
    fields["date_of_connection"] = extract_with_regex(
        combined, r"Date\s*of\s*Connection\s*:\s*(\d{2}/\d{2}/\d{4})"
    )

    # GSTIN - Consumer's (not MSEDCL's from header)
    # Consumer GSTIN appears in details section followed by PAN
    if re.search(r"GSTIN\s*:\s*PAN\s*:", combined):
        fields["gstin"] = None  # Consumer GSTIN is blank
    else:
        gstin_match = re.search(r"GSTIN\s*:\s*([A-Z0-9]{15})\s+PAN\s*:", combined)
        if gstin_match:
            fields["gstin"] = gstin_match.group(1)

    # Supply At
    fields["supply_at"] = "HT" if "Metering Type : HT" in combined else None

    # Electricity Duty Category
    fields["elec_duty"] = extract_with_regex(combined, r"Elec\.?\s*Duty\s*:\s*(\d+\s*PART\s*\w+)")

    # PAN
    fields["pan"] = extract_with_regex(combined, r"PAN\s*:\s*([A-Z]{5}\d{4}[A-Z])")

    # =========================================================================
    # SECTION 2: PREVIOUS HIGHEST & SECURITY (Fields 30-35)
    # =========================================================================

    # Previous Highest Month and Demand
    prev_highest = re.search(r"(\d+)\s*\((\w{3})\)", combined)
    if prev_highest:
        fields["prev_highest_bill_demand_kva"] = prev_highest.group(1)
        fields["prev_highest_month"] = prev_highest.group(2)

    # Security Deposits
    fields["security_deposit_held"] = clean_number(
        extract_with_regex(combined, r"Security\s*Deposit\s*Held\s*Rs\.?\s*:\s*([\d,]+\.?\d*)")
    )
    fields["bank_guarantee"] = clean_number(
        extract_with_regex(combined, r"Bank\s*Guarantee\s*Rs\.?\s*:\s*([\d,]+\.?\d*)")
    )
    fields["addl_sd_demanded"] = clean_number(
        extract_with_regex(combined, r"Addl\.?\s*S\.?D\.?\s*Demanded\s*Rs\.?\s*:\s*([\d,]+\.?\d*)")
    )
    fields["sd_arrears"] = clean_number(
        extract_with_regex(combined, r"S\.?D\.?\s*Arrears\s*Rs\.?\s*:\s*([\d,]+\.?\d*)")
    )

    # =========================================================================
    # SECTION 3: BILL INFO & LOCATION (Fields 36-39)
    # =========================================================================

    # Bill Month
    fields["bill_month_of"] = extract_with_regex(
        combined, r"BILL\s*(?:OF\s*SUPPLY\s*)?FOR\s*THE\s*MONTH\s*OF\s+(\w+-\d{4})"
    )

    # Location Hierarchy - GENERALIZED for all circles
    # Pattern: "CIRCLE_NAME CIRCLE - CODE DIVISION_NAME - CODE SUB_DIV_NAME - CODE"
    location_match = re.search(
        r"([A-Z]+)\s+CIRCLE\s*-\s*(\d+)\s+([A-Z\s]+)\s*-\s*(\d+)\s+([A-Z\s]+(?:SUB[-\s]?DI(?:V(?:ISION)?)?)?)\s*-\s*(\d+)",
        combined
    )
    if location_match:
        circle_name = location_match.group(1).strip()
        circle_code = location_match.group(2)
        div_name = location_match.group(3).strip()
        div_code = location_match.group(4)
        subdiv_name = location_match.group(5).strip()
        subdiv_code = location_match.group(6)

        fields["circle"] = f"{circle_name} CIRCLE - {circle_code}"
        fields["division"] = f"{div_name} - {div_code}"
        fields["sub_division"] = f"{subdiv_name} - {subdiv_code}"
    else:
        # Fallback: Try simpler patterns
        fields["circle"] = extract_with_regex(combined, r"([A-Z]+\s+CIRCLE\s*-\s*\d+)")
        fields["division"] = extract_with_regex(combined, r"CIRCLE\s*-\s*\d+\s+([A-Z\s]+-\s*\d+)")
        fields["sub_division"] = extract_with_regex(combined, r"SUB[-\s]?DI(?:V)?\s*-\s*(\d+)")

    # =========================================================================
    # SECTION 4: TOD ZONE CHARGES (Fields 40-55) - 4 Zones x 4 fields each
    # =========================================================================

    # TOD Zone A: 00:00-06:00 & 22:00-24:00 (Night hours - typically negative rate)
    tod_a = re.search(
        r"A\s+(?:\d{2}:\d{2}\s*Hrs?[-\s]*\d{2}:\d{2}\s*Hrs?\s*&?\s*\d{2}:\d{2}\s*Hrs?[-\s]*\d{2}:\d{2}\s*Hrs?\s*)?"
        r"([\d,]+)\s+([-\d.]+)\s+([-\d,.]+)",
        combined
    )
    if tod_a:
        fields["tod_zone1_units"] = clean_number(tod_a.group(1))
        fields["tod_zone1_rate"] = tod_a.group(2)
        fields["tod_zone1_charges"] = clean_number(tod_a.group(3))

    # TOD Zone B: 06:00-09:00 & 12:00-18:00
    tod_b = re.search(
        r"B\s+(?:\d{2}:\d{2}\s*Hrs?[-\s]*\d{2}:\d{2}\s*Hrs?\s*&?\s*\d{2}:\d{2}\s*Hrs?[-\s]*\d{2}:\d{2}\s*Hrs?\s*)?"
        r"([\d,]+)\s+([-\d.]+)\s+([-\d,.]+)",
        combined
    )
    if tod_b:
        fields["tod_zone2_units"] = clean_number(tod_b.group(1))
        fields["tod_zone2_rate"] = tod_b.group(2)
        fields["tod_zone2_charges"] = clean_number(tod_b.group(3))

    # TOD Zone C: 09:00-12:00
    tod_c = re.search(
        r"C\s+(?:09:00\s*Hrs?[-\s]*12:00\s*Hrs?\s*)?([\d,]+)\s+([-\d.]+)\s+([-\d,.]+)",
        combined
    )
    if tod_c:
        fields["tod_zone3_units"] = clean_number(tod_c.group(1))
        fields["tod_zone3_rate"] = tod_c.group(2)
        fields["tod_zone3_charges"] = clean_number(tod_c.group(3))

    # TOD Zone D: 18:00-22:00 (Peak hours - typically highest rate)
    tod_d = re.search(
        r"D\s+(?:18:00\s*Hrs?[-\s]*22:00\s*Hrs?\s*)?([\d,]+)\s+([-\d.]+)\s+([-\d,.]+)",
        combined
    )
    if tod_d:
        fields["tod_zone4_units"] = clean_number(tod_d.group(1))
        fields["tod_zone4_rate"] = tod_d.group(2)
        fields["tod_zone4_charges"] = clean_number(tod_d.group(3))

    # Alternative TOD table format from tables_text
    # Pattern: TIMING | Units | Rate | Charges Rs.
    tod_table = re.findall(
        r"(\d{2}:\d{2}\s*Hrs?[-\s]*\d{2}:\d{2}\s*Hrs?(?:\s*&\s*\d{2}:\d{2}\s*Hrs?[-\s]*\d{2}:\d{2}\s*Hrs?)?)\s*\|\s*([\d,]+)\s*\|\s*([-\d.]+)\s*\|\s*([-\d,.]+)",
        tables_text or combined
    )
    for timing, units, rate, charges in tod_table:
        if "22:00" in timing and "06:00" in timing:  # Zone A
            fields["tod_zone1_units"] = fields.get("tod_zone1_units") or clean_number(units)
            fields["tod_zone1_rate"] = fields.get("tod_zone1_rate") or rate
            fields["tod_zone1_charges"] = fields.get("tod_zone1_charges") or clean_number(charges)
        elif "09:00" in timing and "12:00" in timing:  # Zone C
            fields["tod_zone3_units"] = fields.get("tod_zone3_units") or clean_number(units)
            fields["tod_zone3_rate"] = fields.get("tod_zone3_rate") or rate
            fields["tod_zone3_charges"] = fields.get("tod_zone3_charges") or clean_number(charges)
        elif "18:00" in timing and "22:00" in timing:  # Zone D
            fields["tod_zone4_units"] = fields.get("tod_zone4_units") or clean_number(units)
            fields["tod_zone4_rate"] = fields.get("tod_zone4_rate") or rate
            fields["tod_zone4_charges"] = fields.get("tod_zone4_charges") or clean_number(charges)
        elif "06:00" in timing:  # Zone B (remaining)
            fields["tod_zone2_units"] = fields.get("tod_zone2_units") or clean_number(units)
            fields["tod_zone2_rate"] = fields.get("tod_zone2_rate") or rate
            fields["tod_zone2_charges"] = fields.get("tod_zone2_charges") or clean_number(charges)

    # Calculate TOD Zone demand from billing demand if available
    billed_demand = fields.get("billed_demand_kva")
    if billed_demand:
        # Demand is typically same across zones for HT consumers
        for zone in ["tod_zone1_demand", "tod_zone2_demand", "tod_zone3_demand", "tod_zone4_demand"]:
            fields[zone] = fields.get(zone) or billed_demand

    # =========================================================================
    # SECTION 5: READING DETAILS (Fields 56-69) - Current & Previous
    # =========================================================================

    # Current Reading - All columns: Date, KWH, KVAH, RKVAH(LAG), RKVAH(LEAD), KW(MD), KVA(MD)
    current_match = re.search(
        r"Current\s+(\d{2}/\d{2}/\d{4})\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if current_match:
        fields["reading_date_current"] = current_match.group(1)
        fields["reading_current_kwh"] = current_match.group(2)
        fields["reading_current_kvah"] = current_match.group(3)
        fields["reading_current_rkvah_lag"] = current_match.group(4)
        fields["reading_current_rkvah_lead"] = current_match.group(5)
        fields["reading_current_kw_md"] = current_match.group(6)
        fields["reading_current_kva_md"] = current_match.group(7)
    else:
        # Try 6-column format (without separate KVAH column)
        current_match = re.search(
            r"Current\s+(\d{2}/\d{2}/\d{4})\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
            combined
        )
        if current_match:
            fields["reading_date_current"] = current_match.group(1)
            fields["reading_current_kwh"] = current_match.group(2)
            fields["reading_current_rkvah_lag"] = current_match.group(3)
            fields["reading_current_rkvah_lead"] = current_match.group(4)
            fields["reading_current_kw_md"] = current_match.group(5)
            fields["reading_current_kva_md"] = current_match.group(6)

    # Previous Reading
    previous_match = re.search(
        r"Previous\s+(\d{2}/\d{2}/\d{4})\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if previous_match:
        fields["reading_date_previous"] = previous_match.group(1)
        fields["reading_previous_kwh"] = previous_match.group(2)
        fields["reading_previous_kvah"] = previous_match.group(3)
        fields["reading_previous_rkvah_lag"] = previous_match.group(4)
        fields["reading_previous_rkvah_lead"] = previous_match.group(5)
        fields["reading_previous_kw_md"] = previous_match.group(6)
        fields["reading_previous_kva_md"] = previous_match.group(7)
    else:
        # Try 4-column format
        previous_match = re.search(
            r"Previous\s+(\d{2}/\d{2}/\d{4})\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
            combined
        )
        if previous_match:
            fields["reading_date_previous"] = previous_match.group(1)
            fields["reading_previous_kwh"] = previous_match.group(2)
            fields["reading_previous_rkvah_lag"] = previous_match.group(3)
            fields["reading_previous_rkvah_lead"] = previous_match.group(4)

    # =========================================================================
    # SECTION 6: DIFFERENCE, MF, CONSUMPTION (Fields 70-111)
    # =========================================================================

    # Difference - All columns
    diff_match = re.search(
        r"Difference\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if diff_match:
        fields["difference_kwh"] = diff_match.group(1)
        fields["difference_kvah"] = diff_match.group(2)
        fields["difference_rkvah_lag"] = diff_match.group(3)
        fields["difference_rkvah_lead"] = diff_match.group(4)
        fields["difference_kw_md"] = diff_match.group(5)
        fields["difference_kva_md"] = diff_match.group(6)
    else:
        # Try 4-column format
        diff_match = re.search(r"Difference\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", combined)
        if diff_match:
            fields["difference_kwh"] = diff_match.group(1)
            fields["difference_rkvah_lag"] = diff_match.group(2)
            fields["difference_rkvah_lead"] = diff_match.group(3)

    # Multiplying Factor - All columns
    mf_match = re.search(
        r"Multiplying\s*Factor\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if mf_match:
        fields["mf_kwh"] = mf_match.group(1)
        fields["mf_kvah"] = mf_match.group(2)
        fields["mf_rkvah_lag"] = mf_match.group(3)
        fields["mf_rkvah_lead"] = mf_match.group(4)
        fields["mf_kw_md"] = mf_match.group(5)
        fields["mf_kva_md"] = mf_match.group(6)
    else:
        mf_match = re.search(
            r"Multiplying\s*Factor\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
            combined
        )
        if mf_match:
            fields["mf_kwh"] = mf_match.group(1)
            fields["mf_rkvah_lag"] = mf_match.group(2)
            fields["mf_rkvah_lead"] = mf_match.group(3)
            fields["mf_kw_md"] = mf_match.group(4)
            fields["mf_kva_md"] = mf_match.group(5)

    # Consumption - All columns
    cons_match = re.search(
        r"^Consumption\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined, re.MULTILINE
    )
    if cons_match:
        fields["consumption_kwh"] = cons_match.group(1)
        fields["consumption_kvah"] = cons_match.group(2)
        fields["consumption_rkvah_lag"] = cons_match.group(3)
        fields["consumption_rkvah_lead"] = cons_match.group(4)
        fields["consumption_kw_md"] = cons_match.group(5)
        fields["consumption_kva_md"] = cons_match.group(6)
    else:
        cons_match = re.search(
            r"^Consumption\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
            combined, re.MULTILINE
        )
        if cons_match:
            fields["consumption_kwh"] = cons_match.group(1)
            fields["consumption_rkvah_lag"] = cons_match.group(2)
            fields["consumption_rkvah_lead"] = cons_match.group(3)
            fields["consumption_kw_md"] = cons_match.group(4)
            fields["consumption_kva_md"] = cons_match.group(5)

    # LT Metering - All columns
    lt_match = re.search(
        r"L\.?T\.?\s*Metering\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if lt_match:
        fields["lt_metering_kwh"] = lt_match.group(1)
        fields["lt_metering_kvah"] = lt_match.group(2)
        fields["lt_metering_rkvah_lag"] = lt_match.group(3)
        fields["lt_metering_rkvah_lead"] = lt_match.group(4)
        fields["lt_metering_kw_md"] = lt_match.group(5)
        fields["lt_metering_kva_md"] = lt_match.group(6)

    # Adjustment (Solar or otherwise) - All columns
    adj_match = re.search(
        r"Adjustment(?:[-\s]?Solar)?\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)",
        combined
    )
    if adj_match:
        fields["adjustment_kwh"] = adj_match.group(1)
        fields["adjustment_kvah"] = adj_match.group(2)
        fields["adjustment_rkvah_lag"] = adj_match.group(3)
        fields["adjustment_rkvah_lead"] = adj_match.group(4)
        fields["adjustment_kw_md"] = adj_match.group(5)
        fields["adjustment_kva_md"] = adj_match.group(6)

    # Assessed Consumption - All columns
    assessed_match = re.search(
        r"Assessed\s*Consumption\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if assessed_match:
        fields["assessed_consump_kwh"] = assessed_match.group(1)
        fields["assessed_consump_kvah"] = assessed_match.group(2)
        fields["assessed_consump_rkvah_lag"] = assessed_match.group(3)
        fields["assessed_consump_rkvah_lead"] = assessed_match.group(4)
        fields["assessed_consump_kw_md"] = assessed_match.group(5)
        fields["assessed_consump_kva_md"] = assessed_match.group(6)

    # Total Consumption - All columns
    total_match = re.search(
        r"Total\s*Consumption\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if total_match:
        fields["total_consumption_kwh"] = total_match.group(1)
        fields["total_consumption_kvah"] = total_match.group(2)
        fields["total_consumption_rkvah_lag"] = total_match.group(3)
        fields["total_consumption_rkvah_lead"] = total_match.group(4)
        fields["total_consumption_kw_md"] = total_match.group(5)
        fields["total_consumption_kva_md"] = total_match.group(6)

    # =========================================================================
    # SECTION 7: BILLING DEMAND & POWER FACTOR (Fields 112-117)
    # =========================================================================

    # Billed Demand
    fields["billed_demand_kva"] = (
        extract_with_regex(combined, r"Billed\s*Demand\s*\(?KVA\)?\s*\n\s*(\d+)") or
        extract_with_regex(combined, r"Billed\s*Demand\s*\(?KVA\)?\s*:\s*(\d+)") or
        extract_with_regex(combined, r"Recorded\s*MD.*?\n\s*(\d+)")
    )

    # Billed Demand Rate
    fields["billed_demand_rate"] = extract_with_regex(
        combined, r"Demand\s*Charges\s*@\s*Rs\.?\s*(\d+)"
    )

    # Power Factor values
    fields["billed_pf"] = extract_with_regex(combined, r"Billed\s*PF\s*:\s*([\d.]+)")

    # Average PF (from text message)
    avg_pf = extract_with_regex(combined, r"(?:average|yearly\s*average)\s*power\s*factor\s*(?:is\s*)?([\d.]+)")
    if avg_pf:
        fields["avg_pf"] = avg_pf.rstrip(".")

    # Assessed PF
    fields["assessed_pf"] = extract_with_regex(combined, r"Assessed\s*P\.?F\.?\s*:\s*([\d.]+)")

    # Load Factor
    fields["load_factor"] = extract_with_regex(combined, r"L\.?F\.?\s*[:=]\s*(\d+)")

    # =========================================================================
    # SECTION 8: ELECTRICITY DUTY DETAILS (Fields 118-126)
    # =========================================================================

    # ED section: 3 rows (Industrial, Residential, Commercial) x 3 cols (Base, Rate, Amount)
    ed_section = re.search(
        r"E\.?D\.?\s*on\s*\(Rs\.?\)\s+Rate\s*%\s+Amount\s*Rs\.?\s*\n"
        r"([\d,]+\.?\d*)\s+([\d.]+)\s+([\d,]+\.?\d*)\s*\n"
        r"([\d,]+\.?\d*)\s+([\d.]+)\s+([\d,]+\.?\d*)\s*\n"
        r"([\d,]+\.?\d*)\s+([\d.]+)\s+([\d,]+\.?\d*)",
        combined
    )
    if ed_section:
        fields["ed_industrial_base"] = clean_number(ed_section.group(1))
        fields["ed_industrial_rate"] = ed_section.group(2)
        fields["ed_industrial_amount"] = clean_number(ed_section.group(3))
        fields["ed_residential_base"] = clean_number(ed_section.group(4))
        fields["ed_residential_rate"] = ed_section.group(5)
        fields["ed_residential_amount"] = clean_number(ed_section.group(6))
        fields["ed_commercial_base"] = clean_number(ed_section.group(7))
        fields["ed_commercial_rate"] = ed_section.group(8)
        fields["ed_commercial_amount"] = clean_number(ed_section.group(9))

    # =========================================================================
    # SECTION 9: ENERGY CHARGE DETAILS (Fields 127-135)
    # =========================================================================

    # Industrial Energy Charges
    industrial_match = re.search(r"Industrial\s+([\d,]+)\s+([\d.]+)\s+([\d,]+\.?\d*)", combined)
    if industrial_match:
        fields["ec_industrial_units"] = clean_number(industrial_match.group(1))
        fields["ec_industrial_rate"] = industrial_match.group(2)
        fields["ec_industrial_charges"] = clean_number(industrial_match.group(3))

    # Residential Energy Charges
    residential_match = re.search(r"Residential\s+(\d+)\s+([\d.]+)\s+([\d.]+)", combined)
    if residential_match:
        fields["ec_residential_units"] = residential_match.group(1)
        fields["ec_residential_rate"] = residential_match.group(2)
        fields["ec_residential_charges"] = residential_match.group(3)

    # Commercial Energy Charges
    commercial_match = re.search(r"Commercial\s+(\d+)\s+([\d.]+)\s+([\d.]+)", combined)
    if commercial_match:
        fields["ec_commercial_units"] = commercial_match.group(1)
        fields["ec_commercial_rate"] = commercial_match.group(2)
        fields["ec_commercial_charges"] = commercial_match.group(3)

    # =========================================================================
    # SECTION 10: BILL COMPONENTS (Fields 136-148)
    # =========================================================================

    # Demand Charges
    fields["demand_charges"] = clean_number(
        extract_with_regex(combined, r"Demand\s*Charges\s*@\s*Rs\.?\s*\d+\s+([\d,]+\.?\d*)")
    )

    # Wheeling Charges (with rate)
    wheeling_match = re.search(
        r"Wheeling\s*Charge[^\d]*([\d.]+)\s*(?:Rs/?U|Rs\./U|/Unit)\s+([\d,]+\.?\d*)",
        combined
    )
    if wheeling_match:
        fields["wheeling_rate"] = wheeling_match.group(1)
        fields["wheeling_charges"] = clean_number(wheeling_match.group(2))

    # Energy Charges (total)
    fields["energy_charges"] = clean_number(
        extract_with_regex(combined, r"Energy\s*Charges\s+([\d,]+\.?\d*)")
    )

    # TOD Tariff EC
    fields["tod_tariff_ec"] = clean_number(
        extract_with_regex(combined, r"TOD\s*Tariff\s*EC\s+([-\s\d,]+\.?\d*)")
    )

    # FAC (Fuel Adjustment Charges)
    fac_match = re.search(r"FAC\s*@\s*([\d.]+)\s*(?:Ps\.?/?U|p/?Unit)[^\d]*([\d,]+\.?\d*)", combined)
    if fac_match:
        fields["fac_rate"] = fac_match.group(1)
        fields["fac"] = clean_number(fac_match.group(2))

    # Electricity Duty
    fields["electricity_duty"] = clean_number(
        extract_with_regex(combined, r"^Electricity\s*Duty\s+([\d,]+\.?\d*)", )
    )

    # Other Charges
    fields["other_charges"] = clean_number(
        extract_with_regex(combined, r"Other\s*[Cc]harges\s+([\d,]+\.?\d*)")
    )

    # Tax on Sale
    tax_match = re.search(r"Tax\s*on\s*Sale[^@]*@\s*([\d.]+)\s*(?:Ps\.?/?U|p\s*/?Unit)[^\d]*([\d,]+\.?\d*)", combined)
    if tax_match:
        fields["tax_rate"] = tax_match.group(1)
        fields["tax_on_sale"] = clean_number(tax_match.group(2))

    # PF Penal Charges / PF Incentive
    fields["pf_penal_charges"] = clean_number(
        extract_with_regex(combined, r"P\.?F\.?\s*Penal\s*Charges\s+([\d,]+\.?\d*)")
    )

    # Charges for Excess Demand
    fields["charges_excess_demand"] = clean_number(
        extract_with_regex(combined, r"Charges\s*[Ff]or\s*Excess\s*Demand\s+([\d,]+\.?\d*)")
    )

    # NDDF Benefits
    fields["nddf_benefits"] = clean_number(
        extract_with_regex(combined, r"NDDF\s*(?:BENEFITS|Benefits)\s+([-\d,]+\.?\d*)")
    )

    # Debit Bill Adjustment
    fields["debit_bill_adjustment"] = clean_number(
        extract_with_regex(combined, r"Debit\s*Bill\s*Adjustment\s+([\d,]+\.?\d*)")
    )

    # Total Current Bill
    fields["total_current_bill"] = clean_number(
        extract_with_regex(combined, r"TOTAL\s*CURRENT\s*BILL\s*(?:AS\s*PER\s*TARIFF)?\s+([\d,]+\.?\d*)")
    )

    # =========================================================================
    # SECTION 11: ARREARS & INTEREST (Fields 149-152)
    # =========================================================================

    fields["current_interest"] = extract_with_regex(combined, r"Current\s*Interest\s+([\d.]+)")
    fields["principal_arrears"] = extract_with_regex(combined, r"Principal\s*Arrears\s+([\d.]+)")
    fields["interest_arrears"] = extract_with_regex(combined, r"Interest\s*Arrears\s+([\d.]+)")

    # Total Bill Rounded
    fields["total_bill_rounded"] = clean_number(
        extract_with_regex(combined, r"Total\s*Bill.*?Rs\.?\s*\n.*?([\d,]+)\s+([\d,]+)\s+([\d,]+)", )
    )

    # Parse all three amounts from "Total Bill Amount Payable Rs." line
    bill_amounts = re.search(
        r"Total\s*Bill\s*Amount\s*Payable\s*Rs\.?\s*\n.*?([\d,]+)\s+([\d,]+)\s+([\d,]+)",
        combined
    )
    if bill_amounts:
        fields["if_paid_upto_amount"] = clean_number(bill_amounts.group(1))
        fields["total_bill_rounded"] = clean_number(bill_amounts.group(2))
        fields["if_paid_after_amount"] = clean_number(bill_amounts.group(3))

    # =========================================================================
    # SECTION 12: PAYMENT DETAILS (Fields 153-156)
    # =========================================================================

    fields["delayed_payment_charges"] = clean_number(
        extract_with_regex(combined, r"Delay(?:ed)?\s*Payment\s*Charges\s*Rs\.?\s+([\d,]+\.?\d*)")
    )

    fields["amount_in_words"] = extract_with_regex(combined, r"Amount\s*[Ii]n\s*Words\s+(.+?ONLY)")

    # =========================================================================
    # SECTION 13: SOLAR TARIFF (Fields 157-201) - 4 Slots + Total
    # =========================================================================

    # TOTAL row for solar import/export
    total_row = re.search(
        r"TOTAL\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if total_row:
        fields["solar_total_import_units"] = total_row.group(1)
        fields["solar_total_export_units"] = total_row.group(2)
        fields["offset_units"] = total_row.group(3)
        fields["previous_banked"] = total_row.group(4)
        fields["current_banked"] = total_row.group(5)
        fields["banking_charge_unit"] = total_row.group(6)

    # Export Meter readings
    export_meter = re.search(
        r"TOD\s*EXPORT\s*METER\s*\n"
        r"(\d{2}/\d{2}/\d{2})\s+([\d.]+).*?\n"
        r"([\d-]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if export_meter:
        fields["solar_export_meter_no"] = export_meter.group(3)
        fields["solar_total_export_current"] = export_meter.group(2)
        fields["solar_total_export_previous"] = export_meter.group(4)

    # Generation Meter readings
    gen_meter = re.search(
        r"TOD\s*SOLAR\s*GENERATION\s*METER\s*\n"
        r"(\d{2}/\d{2}/\d{2})\s+([\d.]+).*?\n"
        r"([\d-]+)\s+([\d.]+)\s+([\d.]+)",
        combined
    )
    if gen_meter:
        fields["solar_gen_meter_no"] = gen_meter.group(3)
        fields["solar_total_gen_current"] = gen_meter.group(2)
        fields["solar_total_gen_previous"] = gen_meter.group(4)

    # Slotwise solar data extraction (A, B, C, D slots)
    for slot, slot_name in [("A", "solar_slot_a"), ("B", "solar_slot_b"),
                            ("C", "solar_slot_c"), ("D", "solar_slot_d")]:
        # Import units
        import_match = re.search(rf"Industrial\s+([\d.]+)\s+([\d.]+)\s*\nSLOT\s*{slot}", combined)
        if import_match:
            fields[f"{slot_name}_import_units"] = import_match.group(1)

        # Export units
        export_match = re.search(rf"SLOT\s*{slot}\s+Residential\s+([\d.]+)\s+([\d.]+)", combined)
        if export_match:
            fields[f"{slot_name}_export_units"] = export_match.group(2)

    # =========================================================================
    # SECTION 14: BANKING (Fields 202-206)
    # =========================================================================

    # Already extracted from TOTAL row above
    # Additional fallback patterns
    if not fields.get("offset_units"):
        fields["offset_units"] = extract_with_regex(combined, r"Offset\s+([\d.]+)")
    if not fields.get("previous_banked"):
        fields["previous_banked"] = extract_with_regex(combined, r"Pr(?:e)?vious\s*Banked\s+([\d.]+)")
    if not fields.get("current_banked"):
        fields["current_banked"] = extract_with_regex(combined, r"Current\s*Banked\s+([\d.]+)")
    if not fields.get("billed_units"):
        fields["billed_units"] = extract_with_regex(combined, r"Billed\s+([\d.]+)")

    # =========================================================================
    # SECTION 15: PAYMENT DATES (Fields 207-214)
    # =========================================================================

    fields["bill_date"] = extract_with_regex(combined, r"BILL\s*DATE\s+(\d{2}/\d{2}/\d{4})")
    fields["due_date"] = extract_with_regex(combined, r"DUE\s*DATE\s+(\d{2}/\d{2}/\d{4})")
    fields["if_paid_upto"] = extract_with_regex(combined, r"IF\s*PAID\s*UPTO\s+(\d{2}/\d{2}/\d{4})")
    fields["if_paid_after"] = extract_with_regex(combined, r"IF\s*PAID\s*AFTER\s+(\d{2}/\d{2}/\d{4})")

    # Payment amounts (associated with dates)
    # Bill date amount - typically same as total bill
    bill_date_amount = re.search(r"BILL\s*DATE\s+\d{2}/\d{2}/\d{4}\s*\n\s*([\d,]+)", combined)
    if bill_date_amount:
        fields["bill_date_amount"] = clean_number(bill_date_amount.group(1))

    # Due date amount
    due_date_amount = re.search(r"DUE\s*DATE\s+\d{2}/\d{2}/\d{4}\s*\n.*?([\d,]+)", combined)
    if due_date_amount:
        fields["due_date_amount"] = clean_number(due_date_amount.group(1))

    # =========================================================================
    # SECTION 16: LAST PAYMENT & MESSAGE (Fields 215-217)
    # =========================================================================

    fields["last_receipt_no_date"] = extract_with_regex(
        combined, r"Last\s*Receipt\s*No\.?/?Date\s*:\s*(.+?)(?:\n|$)"
    )
    fields["last_month_payment"] = clean_number(
        extract_with_regex(combined, r"Last\s*Month\s*Payment\s*:\s*([\d,]+\.?\d*)")
    )
    fields["message"] = extract_with_regex(combined, r"IMPORTANT\s*MESSAGES?\s*\n(.+?)(?=TERMS|$)")

    # =========================================================================
    # SECTION 17: ADDITIONAL FIELDS (Subsidies, Rebates, etc.)
    # =========================================================================

    # Prompt Payment Discount
    ppd_match = re.search(r"Prompt\s*Payment\s*Discount\s+([-\d,]+\.?\d*)", combined)
    if ppd_match:
        fields["prompt_payment_discount"] = clean_number(ppd_match.group(1))

    # Load Factor Incentive
    lf_incentive = extract_with_regex(combined, r"Load\s*Factor\s*Incentive\s+([-\d,]+\.?\d*)")
    if lf_incentive:
        fields["load_factor_incentive"] = clean_number(lf_incentive)

    # Incremental Consumption Rebate
    icr_match = re.search(r"Incremental\s*Consum(?:ption)?\.?\s*Rebate\s+([-\d,]+\.?\d*)", combined)
    if icr_match:
        fields["incremental_consumption_rebate"] = clean_number(icr_match.group(1))

    # Bulk Consumption Rebate
    bcr_match = re.search(r"Bulk\s*Consumption\s*Rebate\s+([-\d,]+\.?\d*)", combined)
    if bcr_match:
        fields["bulk_consumption_rebate"] = clean_number(bcr_match.group(1))

    # Tax Collection at Source
    tcs_match = re.search(r"Tax\s*Collection\s*at\s*Source\s+([\d,]+\.?\d*)", combined)
    if tcs_match:
        fields["tax_collection_at_source"] = clean_number(tcs_match.group(1))

    # Region Subsidy
    region_subsidy = extract_with_regex(combined, r"Region\s*Subsidy\s+([\d,]+\.?\d*)")
    if region_subsidy:
        fields["region_subsidy"] = clean_number(region_subsidy)

    # Textile Subsidy
    textile_subsidy = extract_with_regex(combined, r"Textile\s*Subsidy\s+([\d,]+\.?\d*)")
    if textile_subsidy:
        fields["textile_subsidy"] = clean_number(textile_subsidy)

    # Government Subsidy
    govt_subsidy = re.search(r"Subsidy\s*from\s*Govt.*?(\d[\d,]*\.?\d*)", combined)
    if govt_subsidy:
        fields["govt_subsidy"] = clean_number(govt_subsidy.group(1))

    return fields
