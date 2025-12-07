"""HTML parsing utilities for extracting structured data from MSEDCL bill pages"""

from datetime import date
from typing import Optional, Dict, Any
import re
import structlog
from bs4 import BeautifulSoup

from src.utils.date_parser import parse_bill_date, parse_bill_amount

logger = structlog.get_logger(__name__)


class BillParser:
    """Parser for extracting structured data from MSEDCL bill HTML pages."""

    @staticmethod
    def parse_bill_html(html_content: str) -> Optional[Dict[str, Any]]:
        """Parse bill HTML and extract all relevant data.

        Extracts:
        - bill_number
        - bill_date
        - bill_month (first day of month)
        - due_date
        - amount
        - meter_reading (previous and current)
        - consumption (units)
        - charges breakdown (energy, fixed, tax, etc.)
        - meter_number
        - service_period

        Args:
            html_content: Raw HTML content from bill page

        Returns:
            Dictionary with extracted bill data, or None if parsing fails

        """
        if not html_content:
            logger.warning("Empty HTML content provided")
            return None

        try:
            soup = BeautifulSoup(html_content, "html.parser")

            bill_data = {
                "bill_number": BillParser._extract_bill_number(soup),
                "bill_date": BillParser._extract_bill_date(soup),
                "due_date": BillParser._extract_due_date(soup),
                "amount": BillParser._extract_amount(soup),
                "meter_details": BillParser._extract_meter_details(soup),
                "consumption": BillParser._extract_consumption(soup),
                "charges": BillParser._extract_charges(soup),
                "meter_number": BillParser._extract_meter_number(soup),
                "service_period": BillParser._extract_service_period(soup),
                "consumer_name": BillParser._extract_consumer_name(soup),
                "consumer_address": BillParser._extract_consumer_address(soup),
            }

            # Convert bill_date to bill_month (first day of month)
            if bill_data["bill_date"]:
                bill_data["bill_month"] = date(
                    bill_data["bill_date"].year,
                    bill_data["bill_date"].month,
                    1,
                )

            logger.debug(
                "Bill HTML parsed successfully",
                bill_number=bill_data.get("bill_number"),
                bill_date=bill_data.get("bill_date"),
            )

            return bill_data

        except Exception as e:
            logger.error(
                "Failed to parse bill HTML",
                error=str(e),
                exc_info=True,
            )
            return None

    @staticmethod
    def _extract_bill_number(soup: BeautifulSoup) -> Optional[str]:
        """Extract bill number from HTML.

        Looks for patterns like:
        - "Bill #: 12345"
        - "Bill Number: 12345"
        - Label "Bill#" followed by number
        """
        patterns = [
            r"Bill\s*#?\s*:?\s*(\d+)",
            r"Bill\s*Number\s*:?\s*(\d+)",
            r"Bill\s*(\d{6,})",
        ]

        for pattern in patterns:
            match = re.search(pattern, soup.get_text(), re.IGNORECASE)
            if match:
                return match.group(1)

        # Try to find in table cells
        for cell in soup.find_all(["td", "span", "div"]):
            text = cell.get_text(strip=True)
            if "bill" in text.lower():
                match = re.search(r"(\d{6,})", text)
                if match:
                    return match.group(1)

        logger.debug("Could not extract bill number from HTML")
        return None

    @staticmethod
    def _extract_bill_date(soup: BeautifulSoup) -> Optional[date]:
        """Extract bill generation/issue date from HTML."""
        patterns = [
            r"Bill\s+Date\s*:?\s*([\w\s,-/]+)",
            r"Generated\s+Date\s*:?\s*([\w\s,-/]+)",
            r"Issue\s+Date\s*:?\s*([\w\s,-/]+)",
            r"Date\s+of\s+Issue\s*:?\s*([\w\s,-/]+)",
        ]

        text = soup.get_text()
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                date_str = match.group(1).strip()
                bill_date = parse_bill_date(date_str)
                if bill_date:
                    return bill_date

        logger.debug("Could not extract bill date")
        return None

    @staticmethod
    def _extract_due_date(soup: BeautifulSoup) -> Optional[date]:
        """Extract payment due date from HTML."""
        patterns = [
            r"Due\s+Date\s*:?\s*([\w\s,-/]+)",
            r"Last\s+Date\s+of\s+Payment\s*:?\s*([\w\s,-/]+)",
            r"Payment\s+Due\s+By\s*:?\s*([\w\s,-/]+)",
        ]

        text = soup.get_text()
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                date_str = match.group(1).strip()
                due_date = parse_bill_date(date_str)
                if due_date:
                    return due_date

        logger.debug("Could not extract due date")
        return None

    @staticmethod
    def _extract_amount(soup: BeautifulSoup) -> Optional[float]:
        """Extract bill amount (total due) from HTML."""
        patterns = [
            r"Total\s+Amount\s+Due\s*:?\s*([\d,₹.\s]+)",
            r"Amount\s+Due\s*:?\s*([\d,₹.\s]+)",
            r"Bill\s+Amount\s*:?\s*([\d,₹.\s]+)",
            r"Total\s+Bill\s*:?\s*([\d,₹.\s]+)",
        ]

        text = soup.get_text()
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                amount_str = match.group(1).strip()
                amount = parse_bill_amount(amount_str)
                if amount:
                    return amount

        logger.debug("Could not extract bill amount")
        return None

    @staticmethod
    def _extract_meter_details(soup: BeautifulSoup) -> Optional[Dict[str, Any]]:
        """Extract meter readings (previous and current) from HTML."""
        try:
            meter_details = {}

            patterns_prev = [
                r"Previous\s+Reading\s*:?\s*([\d,.\s]+)",
                r"Last\s+Reading\s*:?\s*([\d,.\s]+)",
                r"Previous\s+Meter\s+Reading\s*:?\s*([\d,.\s]+)",
            ]

            patterns_curr = [
                r"Current\s+Reading\s*:?\s*([\d,.\s]+)",
                r"Present\s+Reading\s*:?\s*([\d,.\s]+)",
                r"Current\s+Meter\s+Reading\s*:?\s*([\d,.\s]+)",
            ]

            text = soup.get_text()

            # Extract previous reading
            for pattern in patterns_prev:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    reading_str = match.group(1).strip().replace(",", "")
                    try:
                        meter_details["previous_reading"] = float(reading_str)
                        break
                    except ValueError:
                        pass

            # Extract current reading
            for pattern in patterns_curr:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    reading_str = match.group(1).strip().replace(",", "")
                    try:
                        meter_details["current_reading"] = float(reading_str)
                        break
                    except ValueError:
                        pass

            return meter_details if meter_details else None

        except Exception as e:
            logger.warning(f"Error extracting meter details: {str(e)}")
            return None

    @staticmethod
    def _extract_consumption(soup: BeautifulSoup) -> Optional[Dict[str, Any]]:
        """Extract consumption data (units consumed) from HTML."""
        try:
            consumption = {}

            patterns = [
                r"Units\s+Consumed\s*:?\s*([\d,.\s]+)",
                r"Consumption\s*:?\s*([\d,.\s]+)",
                r"Units\s+Billed\s*:?\s*([\d,.\s]+)",
            ]

            text = soup.get_text()

            for pattern in patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    units_str = match.group(1).strip().replace(",", "")
                    try:
                        consumption["units_consumed"] = float(units_str)
                        break
                    except ValueError:
                        pass

            return consumption if consumption else None

        except Exception as e:
            logger.warning(f"Error extracting consumption: {str(e)}")
            return None

    @staticmethod
    def _extract_charges(soup: BeautifulSoup) -> Optional[Dict[str, Any]]:
        """Extract charge breakdowns from HTML.

        Looks for:
        - Energy charges
        - Fixed charges
        - Taxes (VAT, GST)
        - Surcharges
        """
        try:
            charges = {}

            # Look for charge tables or sections
            text = soup.get_text()

            charge_patterns = {
                "energy_charges": [
                    r"Energy\s+Charges?\s*:?\s*([\d,₹.\s]+)",
                    r"Units?\s+Charge\s*:?\s*([\d,₹.\s]+)",
                ],
                "fixed_charges": [
                    r"Fixed\s+Charges?\s*:?\s*([\d,₹.\s]+)",
                    r"Meter\s+Rent\s*:?\s*([\d,₹.\s]+)",
                ],
                "taxes": [
                    r"Tax\s*:?\s*([\d,₹.\s]+)",
                    r"VAT\s*:?\s*([\d,₹.\s]+)",
                    r"GST\s*:?\s*([\d,₹.\s]+)",
                ],
                "surcharge": [
                    r"Surcharge\s*:?\s*([\d,₹.\s]+)",
                    r"Late\s+Charges?\s*:?\s*([\d,₹.\s]+)",
                ],
            }

            for charge_type, patterns in charge_patterns.items():
                for pattern in patterns:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if match:
                        amount_str = match.group(1).strip()
                        amount = parse_bill_amount(amount_str)
                        if amount:
                            charges[charge_type] = amount
                            break

            return charges if charges else None

        except Exception as e:
            logger.warning(f"Error extracting charges: {str(e)}")
            return None

    @staticmethod
    def _extract_meter_number(soup: BeautifulSoup) -> Optional[str]:
        """Extract meter number from HTML."""
        patterns = [
            r"Meter\s+Number\s*:?\s*(\d+)",
            r"Meter\s*#?\s*:?\s*(\d+)",
            r"Meter\s+ID\s*:?\s*(\d+)",
        ]

        text = soup.get_text()
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1)

        logger.debug("Could not extract meter number")
        return None

    @staticmethod
    def _extract_service_period(soup: BeautifulSoup) -> Optional[Dict[str, Any]]:
        """Extract service/billing period from HTML."""
        try:
            service_period = {}

            patterns_from = [
                r"From\s*:?\s*([\w\s,-/]+)",
                r"Bill\s+Period\s+From\s*:?\s*([\w\s,-/]+)",
            ]

            patterns_to = [
                r"To\s*:?\s*([\w\s,-/]+)",
                r"Bill\s+Period\s+To\s*:?\s*([\w\s,-/]+)",
            ]

            text = soup.get_text()

            for pattern in patterns_from:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    from_date = parse_bill_date(match.group(1).strip())
                    if from_date:
                        service_period["from_date"] = from_date
                        break

            for pattern in patterns_to:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    to_date = parse_bill_date(match.group(1).strip())
                    if to_date:
                        service_period["to_date"] = to_date
                        break

            return service_period if service_period else None

        except Exception as e:
            logger.warning(f"Error extracting service period: {str(e)}")
            return None

    @staticmethod
    def _extract_consumer_name(soup: BeautifulSoup) -> Optional[str]:
        """Extract consumer/customer name from HTML."""
        patterns = [
            r"Consumer\s+Name\s*:?\s*([^\n]+)",
            r"Customer\s+Name\s*:?\s*([^\n]+)",
            r"Name\s*:?\s*([^\n]+)",
        ]

        text = soup.get_text()
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                if name and len(name) > 2:  # Filter out very short matches
                    return name

        logger.debug("Could not extract consumer name")
        return None

    @staticmethod
    def _extract_consumer_address(soup: BeautifulSoup) -> Optional[str]:
        """Extract consumer address from HTML."""
        patterns = [
            r"Address\s*:?\s*([^\n]+(?:\n[^\n]+)?)",
            r"Location\s*:?\s*([^\n]+)",
        ]

        text = soup.get_text()
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                address = match.group(1).strip()
                if address and len(address) > 5:  # Filter out very short matches
                    return address

        logger.debug("Could not extract consumer address")
        return None
