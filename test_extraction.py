"""Test field extraction with patterns."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from src.parser.extractor.pdfplumber_extractor import PdfplumberExtractor
from src.parser.templates.ht_industrial_patterns import extract_all_fields


async def test_extraction():
    """Test extraction using patterns."""
    pdf_path = Path(__file__).parent.parent / "docs" / "2024-12.pdf"

    print(f"Testing extraction with: {pdf_path}")
    print("=" * 70)

    # Initialize extractor
    extractor = PdfplumberExtractor()
    await extractor.initialize()

    # Extract content
    result = await extractor.extract(pdf_path)

    if not result.success:
        print(f"Extraction failed: {result.error}")
        return

    print(f"Raw text: {len(result.raw_text)} chars")

    # Get tables as text
    tables_text = ""
    for table in result.tables:
        for row in table:
            tables_text += " | ".join(str(cell) for cell in row) + "\n"

    print(f"Tables text: {len(tables_text)} chars")

    # Extract fields using patterns
    fields = extract_all_fields(result.raw_text, tables_text)

    print(f"\n{'=' * 70}")
    print(f"EXTRACTED FIELDS: {len(fields)}")
    print("=" * 70)

    # Show all extracted fields
    for name, value in sorted(fields.items()):
        print(f"  {name}: {value[:60]}..." if len(str(value)) > 60 else f"  {name}: {value}")

    # Compare with expected (from baseline)
    expected_fields = {
        "consumer_name", "address", "village", "pincode", "email_id", "mobile_no",
        "activity", "meter_no", "sanctioned_load_kw", "connected_load_kw", "contract_demand_kva",
        "tariff", "urban_rural_flag", "express_feeder_flag", "feeder_voltage_kv",
        "date_of_connection", "category", "gstin", "supply_at", "elec_duty", "pan",
        "prev_highest_mth", "prev_highest_bill_demand_kva", "security_deposit_held",
        "bank_guarantee", "addl_sd_demanded", "sd_arrears",
        "bill_month", "circle", "division", "sub_division",
        "tod_2200_0600_rate", "tod_2200_0600_units", "tod_2200_0600_charges",
        "tod_0600_1800_rate", "tod_0600_1800_units", "tod_0600_1800_charges",
        "tod_0900_1200_rate", "tod_0900_1200_units", "tod_0900_1200_charges",
        "tod_1800_2200_rate", "tod_1800_2200_units", "tod_1800_2200_charges",
        "reading_date_current", "reading_current_kwh", "reading_current_rkvah_lag",
        "reading_current_rkvah_lead", "reading_current_kw_md", "reading_current_kva_md",
        "reading_date_previous", "reading_previous_kwh", "reading_previous_rkvah_lag",
        "reading_previous_rkvah_lead",
        "difference_kwh", "difference_rkvah_lag", "difference_rkvah_lead",
        "mf_kwh", "mf_rkvah_lag", "mf_rkvah_lead", "mf_kw_md", "mf_kva_md",
        "consumption_kwh", "consumption_rkvah_lag", "consumption_rkvah_lead",
        "consumption_kw_md", "consumption_kva_md",
        "lt_metering_kwh", "lt_metering_rkvah_lag", "lt_metering_rkvah_lead",
        "lt_metering_kw_md", "lt_metering_kva_md",
        "adjustment_kwh", "adjustment_rkvah_lag", "adjustment_rkvah_lead",
        "adjustment_kw_md", "adjustment_kva_md",
        "assessed_kwh", "assessed_rkvah_lag", "assessed_rkvah_lead",
        "assessed_kw_md", "assessed_kva_md",
        "total_consumption_kwh", "total_consumption_kvah", "total_consumption_rkvah_lag",
        "total_consumption_rkvah_lead", "total_consumption_kw_md", "total_consumption_kva_md",
        "billed_demand_kva", "billed_demand_rate", "avg_pf", "billed_pf",
        "demand_charges", "wheeling_charges", "energy_charges", "tod_tariff_ec",
        "fac", "electricity_duty", "tax_on_sale", "excess_demand_charges", "debit_bill_adjustment",
        "total_current_bill", "delayed_payment_charges", "principle_arrears",
        "interest_arrears", "current_interest", "total_bill_rounded",
        "if_paid_upto_amount", "if_paid_after_amount", "amount_in_words",
        "industrial_units", "industrial_rate", "industrial_charges",
        "residential_units", "residential_rate", "residential_charges",
        "commercial_units", "commercial_rate", "commercial_charges",
        "ed_industrial_base", "ed_industrial_rate", "ed_industrial_amount",
        "bill_date", "due_date", "if_paid_upto", "if_paid_after",
        "bill_date_amount", "last_receipt_no_date", "last_month_payment",
        "solar_total_import_units", "solar_total_export_units",
        "solar_total_export_current", "solar_total_export_previous",
        "solar_total_gen_current", "solar_total_gen_previous", "solar_total_gen_units",
        "solar_0000_0600_import_units", "solar_0000_0600_export_units",
        "solar_0600_1800_import_units", "solar_0600_1800_export_units",
        "solar_0600_1800_gen_units",
        "solar_0900_1200_import_units", "solar_0900_1200_export_units",
        "solar_0900_1200_gen_units",
        "solar_1800_2200_import_units", "solar_1800_2200_export_units",
        "offset", "previous_banked", "current_banked", "banking_charge_unit",
        "consumer_no",
    }

    found = set(fields.keys())
    missing = expected_fields - found
    extra = found - expected_fields

    print(f"\n{'=' * 70}")
    print("COMPARISON WITH EXPECTED FIELDS")
    print("=" * 70)
    print(f"Expected: {len(expected_fields)}")
    print(f"Found: {len(found)}")
    print(f"Matched: {len(found & expected_fields)}")

    if missing:
        print(f"\nMissing ({len(missing)}):")
        for f in sorted(missing):
            print(f"  - {f}")

    if extra:
        print(f"\nExtra fields ({len(extra)}):")
        for f in sorted(extra):
            print(f"  + {f}")

    # Accuracy
    accuracy = len(found & expected_fields) / len(expected_fields) * 100
    print(f"\n{'=' * 70}")
    print(f"ACCURACY: {accuracy:.1f}% ({len(found & expected_fields)}/{len(expected_fields)})")
    print(f"Benchmark: 98.2%")
    print("=" * 70)

    await extractor.cleanup()


if __name__ == "__main__":
    asyncio.run(test_extraction())
