"""Utility functions for parsing bill dates from MSEDCL portal"""

from datetime import datetime, date
from typing import Optional
import re

import structlog

logger = structlog.get_logger()


def parse_bill_date(date_string: str) -> Optional[date]:
    """Parse bill date string to date object (first day of month).

    Handles various date formats from MSEDCL portal:
    - "Oct 2024"
    - "October 2024"
    - "Oct-24"
    - "10/2024"
    - "2024-10"

    Args:
        date_string: Date string from portal

    Returns:
        date object (first day of month) or None if parsing fails
    """
    if not date_string:
        return None

    date_string = date_string.strip()

    # Try different parsing strategies
    try:
        # Strategy 1: "Oct 2024" or "October 2024"
        try:
            dt = datetime.strptime(date_string, "%b %Y")
            return date(dt.year, dt.month, 1)
        except ValueError:
            pass

        try:
            dt = datetime.strptime(date_string, "%B %Y")
            return date(dt.year, dt.month, 1)
        except ValueError:
            pass

        # Strategy 2: "Oct-24" or "Oct-2024"
        try:
            dt = datetime.strptime(date_string, "%b-%y")
            return date(dt.year, dt.month, 1)
        except ValueError:
            pass

        try:
            dt = datetime.strptime(date_string, "%b-%Y")
            return date(dt.year, dt.month, 1)
        except ValueError:
            pass

        # Strategy 3: "10/2024" or "10-2024"
        try:
            dt = datetime.strptime(date_string, "%m/%Y")
            return date(dt.year, dt.month, 1)
        except ValueError:
            pass

        try:
            dt = datetime.strptime(date_string, "%m-%Y")
            return date(dt.year, dt.month, 1)
        except ValueError:
            pass

        # Strategy 4: "2024-10" (ISO-ish format)
        try:
            dt = datetime.strptime(date_string, "%Y-%m")
            return date(dt.year, dt.month, 1)
        except ValueError:
            pass

        # Strategy 5: Regex extraction - find month name and year
        month_names = {
            "jan": 1, "january": 1,
            "feb": 2, "february": 2,
            "mar": 3, "march": 3,
            "apr": 4, "april": 4,
            "may": 5,
            "jun": 6, "june": 6,
            "jul": 7, "july": 7,
            "aug": 8, "august": 8,
            "sep": 9, "september": 9,
            "oct": 10, "october": 10,
            "nov": 11, "november": 11,
            "dec": 12, "december": 12,
        }

        # Try to extract month name and year
        date_lower = date_string.lower()
        year_match = re.search(r'\b(20\d{2}|\d{2})\b', date_string)

        if year_match:
            year_str = year_match.group(1)
            year = int(year_str)

            # Handle 2-digit year
            if year < 100:
                year = 2000 + year if year < 50 else 1900 + year

            # Find month name
            for month_name, month_num in month_names.items():
                if month_name in date_lower:
                    return date(year, month_num, 1)

        logger.warning(f"Could not parse date string: {date_string}")
        return None

    except Exception as e:
        logger.error(f"Error parsing date '{date_string}': {e}", exc_info=True)
        return None


def parse_bill_amount(amount_string: str) -> Optional[float]:
    """Parse bill amount string to float.

    Handles formats like:
    - "₹1234.56"
    - "1,234.56"
    - "1234.56"
    - "Rs 1234"

    Args:
        amount_string: Amount string from portal

    Returns:
        Float amount or None if parsing fails
    """
    if not amount_string:
        return None

    try:
        # Remove currency symbols and commas
        cleaned = amount_string.strip()
        cleaned = cleaned.replace("₹", "").replace("Rs", "").replace("rs", "")
        cleaned = cleaned.replace(",", "").strip()

        # Convert to float
        amount = float(cleaned)
        return amount

    except Exception as e:
        logger.warning(f"Could not parse amount '{amount_string}': {e}")
        return None


def format_bill_month_for_storage(bill_date: date) -> str:
    """Format bill date for storage path.

    Args:
        bill_date: Bill date object

    Returns:
        Formatted string (e.g., "2024-01")
    """
    return bill_date.strftime("%Y-%m")
