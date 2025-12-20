"""Baseline test - verify pdfplumber extraction matches benchmark results.

This tests raw pdfplumber extraction without our parser implementation.
Expected: 160/163 fields (98.2% accuracy) based on benchmark.
"""

import pdfplumber
from pathlib import Path

# Expected values from benchmark (CSV file)
EXPECTED_FIELDS = {
    "Consumer Name": "M/S S K OIL INDUSTRIES",
    "Address": "CTS NO. 2706/2B",
    "Village": "Jalgaon (M Corp.)",
    "Pincode": "425001",
    "Email ID": "***iljalgaon@rediffmail.com",
    "Mobile No.": "96******88",
    "Activity": "OIL MILL",
    "Meter No.": "Secure(055)-X1254823",
    "Sanctioned load (KW)": "275",
    "Connected Load (KW)": "275.00",
    "Contract Demand (KVA)": "315.00",
    "Tariff": "101 HT-I A",
    "Urban/Rural Flag": "Urban",
    "Express Feeder Flag": "Yes",
    "Feeder Voltage (KV)": "11",
    "Date of Connection": "07/11/1982",
    "Category": "HT-I A",
    "GSTIN": "27AAECM2933K1ZB",
    "Supply at": "HT",
    "Elec.Duty": "10",
    "PAN": "AAGFS1509N",
    "Prev. Highest (Mth)": "AUG",
    "Prev. Highest Bill Demand (KVA)": "203",
    "Security Deposit Held Rs.": "0.00",
    "Bank Guarantee Rs.:": "23,00,000.00",
    "Addl. S.D. Demanded Rs.": "0.00",
    "S.D. Arrears Rs.": "0.00",
    "BILL OF SUPPLY FOR THE MONTH OF": "DEC-2024",
    "Circle": "JALGAON CIRCLE - 590",
    "Division": "JALGAON URBN - 594",
    "Sub Division": "JALGAON URBAN II SUB - 237",
    "TOD Zone - 2200 Hrs-0600 Hrs - Rate": "-1.50",
    "TOD Zone - 2200 Hrs-0600 Hrs - Units": "20,919",
    "TOD Zone - 2200 Hrs-0600 Hrs - Demand": "269",
    "TOD Zone - 2200 Hrs-0600 Hrs - Charges Rs.": "-31378.50",
    "TOD Zone - 0600 Hrs-0900 Hrs & 1200 Hrs-1800 Hrs - Rate": "0.00",
    "TOD Zone - 0600 Hrs-0900 Hrs & 1200 Hrs-1800 Hrs - Units": "21,823",
    "TOD Zone - 0600 Hrs-0900 Hrs & 1200 Hrs-1800 Hrs - Charges Rs.": "0.00",
    "TOD Zone - 0900 Hrs - 1200 Hrs - Rate": "0.80",
    "TOD Zone - 0900 Hrs - 1200 Hrs - Units": "5,929",
    "TOD Zone - 0900 Hrs - 1200 Hrs - Demand": "249",
    "TOD Zone - 0900 Hrs - 1200 Hrs - Charges Rs.": "4743.20",
    "TOD Zone - 1800 Hrs-2200 Hrs - Rate": "1.10",
    "TOD Zone - 1800 Hrs-2200 Hrs - Units": "12,580",
    "TOD Zone - 1800 Hrs-2200 Hrs - Demand": "234",
    "TOD Zone - 1800 Hrs-2200 Hrs - Charges Rs.": "13838.00",
    "Reading Date Current": "31/12/2024",
    "Reading Current - KWH": "1060681.500",
    "Reading Current - RKVAH (LAG)": "73871.500",
    "Reading Curren - RKVAH (LEAD)": "8932.000",
    "Reading Current - KW (MD)": "53.720",
    "Reading Current - KVA (MD)": "53.740",
    "Reading Date Previous": "30/11/2024",
    "Reading Previous - KWH": "1047820.500",
    "Reading Previous - RKVAH (LAG)": "73599.500",
    "Reading Previous - RKVAH (LEAD)": "8634.000",
    "Difference - KWH": "12861.000",
    "Difference - RKVAH (LAG)": "272.000",
    "Difference - RKVAH (LEAD)": "298.000",
    "Multiplying Factor - KWH": "5.000",
    "Multiplying Factor - RKVAH (LAG)": "5.000",
    "Multiplying Factor - RKVAH (LEAD)": "5.000",
    "Multiplying Factor - KW (MD)": "5.000",
    "Multiplying Factor - KVA (MD)": "5.000",
    "Consumption - KWH": "64305.000",
    "Consumption - RKVAH (LAG)": "1360.000",
    "Consumption - RKVAH (LEAD)": "1490.000",
    "Consumption - KW (MD)": "268.600",
    "Consumption - KVA (MD)": "268.700",
    "LT Metering - KWH": "0.000",
    "LT Metering - RKVAH (LAG)": "0.000",
    "LT Metering - RKVAH (LEAD)": "0.000",
    "LT Metering - KW (MD)": "0.000",
    "LT Metering - KVA (MD)": "0.000",
    "Adjustment - KWH": "-3423.000",
    "Adjustment - RKVAH (LAG)": "0.000",
    "Adjustment - RKVAH (LEAD)": "0.000",
    "Adjustment - KW (MD)": "0.000",
    "Adjustment - KVA (MD)": "0.000",
    "Assessed Consump - KWH": "0.000",
    "Assessed Consump - RKVAH (LAG)": "0.000",
    "Assessed Consump - RKVAH (LEAD)": "0.000",
    "Assessed Consump - KW (MD)": "0.000",
    "Assessed Consump - KVA (MD)": "0.000",
    "Total Consumption - KWH": "60882.000",
    "Total Consumption - KVAH": "61249.000",
    "Total Consumption - RKVAH (LAG)": "1360.000",
    "Total Consumption - RKVAH (LEAD)": "1490.000",
    "Total Consumption - KW (MD)": "269.000",
    "Total Consumption - KVA (MD)": "269.000",
    "Billed Demand KVA": "269",
    "Billed Demand KVA @ Rs.": "549",
    "Avg. P.F.": "0.997",
    "Billed P.F.": "0.994",
    "L.F.": "28",
    "Industrial - ED on(Rs.)": "7,23,486.59",
    "Industrial - Rate %": "7.50",
    "Industrial - Amount Rs.": "54,261.49",
    "Residential - ED on(Rs.)": "0.00",
    "Residential - Rate %": "16.00",
    "Residential - Amount Rs.": "0.00",
    "Commercial - ED on(Rs.)": "0.00",
    "Commercial - Rate %": "21.00",
    "Commercial - Amount Rs.": "0.00",
    "Consumption Type - Industrial - Units": "61,249",
    "Consumption Type - Industrial - Rate": "8.36",
    "Consumption Type - Industrial - Charges Rs.": "5,12,041.64",
    "Consumption Type - Residential - Units": "0",
    "Consumption Type - Residential - Rate": "7.16",
    "Consumption Type - Residential - Charges Rs.": "0.00",
    "Consumption Type - Commercial - Units": "0",
    "Consumption Type - Commercial - Rate": "13.21",
    "Consumption Type - Commercial - Charges Rs.": "0.00",
    "Demand Charges": "1,47,681.00",
    "Wheeling Charges": "36,749.40",
    "Energy Charges": "5,12,041.64",
    "TOD Tariff EC": "- 12,797.30",
    "FAC": "39,811.85",
    "Electricity Duty": "54,261.49",
    "Tax on Sale": "11,591.93",
    "Charges for Excess Demand": "0.00",
    "Debit Bill Adjustment": "0.00",
    "TOTAL CURRENT BILL": "7,88,609.51",
    "Current Interest": "0.00",
    "Principle Arrears": "4.54",
    "Interest Arrears": "0.00",
    "Total Bill (Rounded) Rs.": "7,88,610",
    "Delayed Payment Charges Rs.": "9,857.62",
    "Amount in Words": "SEVEN LAKH EIGHTY -EIGHT THOUSAND SIX HUNDRED TEN ONLY",
    "Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - IMPORT - Units": "20793.00",
    "Solar Tariff - 0000 Hrs-0600 Hrs& 2200 Hrs-2400 Hrs - EXPORT - Units": "0.00",
    "Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - IMPORT - Units": "23895.00",
    "Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - EXPORT - Units": "2203.00",
    "Solar Tariff - 0600 Hrs-0900 Hrs& 1200 Hrs-1800 Hrs - GENERATION - Units": "10481.00",
    "Solar Tariff - 0900 Hrs - 1200 Hrs - IMPORT - Units": "7113.00",
    "Solar Tariff - 0900 Hrs - 1200 Hrs - EXPORT - Units": "1220.00",
    "Solar Tariff - 0900 Hrs - 1200 Hrs - GENERATION - Units": "6234.00",
    "Solar Tariff - 1800 Hrs -2200 Hrs - IMPORT - Units": "12505.00",
    "Solar Tariff - 1800 Hrs -2200 Hrs - EXPORT - Units": "0.00",
    "Solar Tariff - TOTAL - IMPORT - Units": "64305.00",
    "Solar Tariff - TOTAL - EXPORT - CURRENT READING": "51655.50",
    "Solar Tariff - TOTAL - EXPORT - PREVIOUS READING": "50971.00",
    "Solar Tariff - TOTAL - EXPORT - Units": "3423.00",
    "Solar Tariff - TOTAL - GENERATION - CURRENT READING": "407474.00",
    "Solar Tariff - TOTAL - GENERATION - PREVIOUS READING": "401896.80",
    "Solar Tariff - TOTAL - GENERATION - Units": "16732",
    "Offset": "3423.00",
    "Prvious Banked": "0",
    "Current Banked": "0.00",
    "Banking Charge Unit": "0.00",
    "BILL DATE": "06/01/2025",
    "DUE DATE": "20/01/2025",
    "IF PAID UPTO": "13/01/2025",
    "IF PAID AFTER": "20/01/2025",
    "BILL DATE -------- AMOUNT": "7,88,610",
    "IF PAID UPTO -------- AMOUNT": "7,63,440",
    "IF PAID AFTER -------- AMOUNT": "7,98,470",
    "Last Receipt No./Date": "2434615011 / 10-12-2024",
    "Last Month Payment": "9,06,270.00",
}


def test_pdfplumber_baseline():
    """Test raw pdfplumber extraction."""
    pdf_path = Path(__file__).parent.parent / "docs" / "2024-12.pdf"

    if not pdf_path.exists():
        print(f"PDF not found: {pdf_path}")
        return

    print(f"Testing pdfplumber baseline with: {pdf_path}")
    print("=" * 70)

    # Extract with pdfplumber
    all_text = ""
    tables_text = ""

    with pdfplumber.open(str(pdf_path)) as pdf:
        print(f"Pages: {len(pdf.pages)}")

        for page in pdf.pages:
            text = page.extract_text() or ""
            all_text += text + "\n"

            # Extract tables
            tables = page.extract_tables()
            for table in tables:
                if table:
                    for row in table:
                        row_text = " | ".join(str(cell) if cell else "" for cell in row)
                        tables_text += row_text + "\n"

    combined = all_text + "\n" + tables_text

    print(f"\nExtracted text length: {len(all_text)} chars")
    print(f"Tables text length: {len(tables_text)} chars")
    print(f"Combined length: {len(combined)} chars")

    # Test each expected field
    print("\n" + "=" * 70)
    print("FIELD VERIFICATION (checking if values exist in extracted text)")
    print("=" * 70)

    found = 0
    not_found = 0
    not_found_fields = []

    for field_name, expected_value in EXPECTED_FIELDS.items():
        # Check if expected value exists in extracted text
        if expected_value in combined:
            found += 1
            status = "OK"
        else:
            # Try without commas for numbers
            cleaned_value = expected_value.replace(",", "")
            if cleaned_value in combined:
                found += 1
                status = "OK"
            else:
                not_found += 1
                not_found_fields.append(field_name)
                status = "NOT FOUND"

        # Show first 20 fields and all not found
        if len(EXPECTED_FIELDS) - not_found - found < 20 or status == "NOT FOUND":
            print(f"[{status}] {field_name}: {expected_value[:50]}...")

    print("\n" + "=" * 70)
    print("BASELINE RESULTS")
    print("=" * 70)
    print(f"Total fields tested: {len(EXPECTED_FIELDS)}")
    print(f"Found in text: {found}")
    print(f"Not found: {not_found}")
    print(f"Accuracy: {found / len(EXPECTED_FIELDS) * 100:.1f}%")

    if not_found_fields:
        print(f"\nFields not found ({len(not_found_fields)}):")
        for f in not_found_fields[:20]:
            print(f"  - {f}: {EXPECTED_FIELDS[f]}")

    print("\n" + "=" * 70)
    print("BENCHMARK COMPARISON")
    print("=" * 70)
    print(f"Benchmark accuracy: 98.2% (160/163 non-empty fields)")
    print(f"Baseline accuracy:  {found / len(EXPECTED_FIELDS) * 100:.1f}% ({found}/{len(EXPECTED_FIELDS)} fields)")

    return found, len(EXPECTED_FIELDS)


if __name__ == "__main__":
    test_pdfplumber_baseline()
