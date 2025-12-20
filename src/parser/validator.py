"""Bill data validator for parsed MSEDCL bills.

Validates extracted data and provides warnings/errors without
rejecting data - all parsed data is saved with validation status.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

import structlog

from src.parser.mapper.field_definitions import (
    BILL_FIELDS,
    FIELD_BY_NAME,
    REQUIRED_FIELDS,
    FieldType,
)


@dataclass
class ValidationResult:
    """Result of bill validation.

    Attributes:
        status: 'valid', 'warnings', or 'errors'
        errors: List of error messages (data integrity issues)
        warnings: List of warning messages (suspicious but acceptable)
        missing_required: List of missing required field names
        confidence_score: 0.0 to 1.0 confidence in data quality
    """

    status: str = "valid"
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    missing_required: List[str] = field(default_factory=list)
    confidence_score: float = 1.0

    def is_valid(self) -> bool:
        """Check if validation passed without errors."""
        return self.status != "errors"

    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        return {
            "status": self.status,
            "errors": self.errors,
            "warnings": self.warnings,
            "missing_required": self.missing_required,
            "confidence_score": self.confidence_score,
        }


class BillValidator:
    """Validates parsed MSEDCL bill data.

    Performs cross-field validation, business rule checks,
    and data quality assessment. Returns warnings/errors
    but always allows data to be saved.
    """

    def __init__(self):
        self.log = structlog.get_logger(__name__)

    def validate(
        self, fields: Dict[str, Any], extraction_errors: Optional[List[str]] = None
    ) -> ValidationResult:
        """Validate parsed bill fields.

        Args:
            fields: Parsed field values
            extraction_errors: Errors from extraction phase

        Returns:
            ValidationResult with status and messages
        """
        result = ValidationResult()

        # Add extraction errors
        if extraction_errors:
            result.errors.extend(extraction_errors)

        # Check required fields
        self._check_required_fields(fields, result)

        # Cross-field validations
        self._validate_consumer_info(fields, result)
        self._validate_dates(fields, result)
        self._validate_readings(fields, result)
        self._validate_charges(fields, result)
        self._validate_totals(fields, result)
        self._validate_tod_data(fields, result)

        # Calculate confidence score
        result.confidence_score = self._calculate_confidence(fields, result)

        # Determine final status
        if result.errors:
            result.status = "errors"
        elif result.warnings:
            result.status = "warnings"
        else:
            result.status = "valid"

        self.log.info(
            "Validation complete",
            status=result.status,
            errors=len(result.errors),
            warnings=len(result.warnings),
            confidence=result.confidence_score,
        )

        return result

    def _check_required_fields(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> None:
        """Check that all required fields are present."""
        for field_def in REQUIRED_FIELDS:
            if field_def.name not in fields or fields[field_def.name] is None:
                result.missing_required.append(field_def.name)
                result.errors.append(f"Required field missing: {field_def.display_name}")

    def _validate_consumer_info(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> None:
        """Validate consumer identification fields."""
        consumer_no = fields.get("consumer_no")
        if consumer_no:
            # MSEDCL consumer numbers typically have specific patterns
            if not self._is_valid_consumer_no(consumer_no):
                result.warnings.append(
                    f"Consumer number format unusual: {consumer_no}"
                )

    def _is_valid_consumer_no(self, consumer_no: str) -> bool:
        """Check if consumer number follows expected format."""
        # MSEDCL consumer numbers are typically numeric, 10-15 digits
        import re
        clean_no = re.sub(r"[\s-]", "", str(consumer_no))
        return clean_no.isdigit() and 8 <= len(clean_no) <= 20

    def _validate_dates(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> None:
        """Validate date fields and relationships."""
        bill_date = fields.get("bill_date")
        due_date = fields.get("due_date")
        current_reading_date = fields.get("current_reading_date")
        previous_reading_date = fields.get("previous_reading_date")

        # Due date should be after bill date
        if bill_date and due_date:
            if isinstance(bill_date, datetime) and isinstance(due_date, datetime):
                if due_date < bill_date:
                    result.warnings.append("Due date is before bill date")

        # Current reading should be after previous reading
        if current_reading_date and previous_reading_date:
            if isinstance(current_reading_date, datetime) and isinstance(
                previous_reading_date, datetime
            ):
                if current_reading_date < previous_reading_date:
                    result.errors.append(
                        "Current reading date is before previous reading date"
                    )

        # Bill date shouldn't be too far in the future
        if bill_date and isinstance(bill_date, datetime):
            if bill_date > datetime.now():
                result.warnings.append("Bill date is in the future")

        # Check number of days makes sense
        no_of_days = fields.get("no_of_days")
        if no_of_days:
            if no_of_days < 1:
                result.errors.append("Number of days is less than 1")
            elif no_of_days > 45:
                result.warnings.append(f"Billing period unusually long: {no_of_days} days")
            elif no_of_days < 25:
                result.warnings.append(f"Billing period unusually short: {no_of_days} days")

    def _validate_readings(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> None:
        """Validate meter readings and consumption."""
        # KWH readings
        current_kwh = fields.get("current_kwh_reading")
        previous_kwh = fields.get("previous_kwh_reading")
        kwh_consumption = fields.get("kwh_consumption")

        if current_kwh is not None and previous_kwh is not None:
            if current_kwh < previous_kwh:
                # Could be meter rollover, warn but don't error
                result.warnings.append(
                    "Current KWH reading less than previous (meter rollover?)"
                )
            elif kwh_consumption is not None:
                mf = fields.get("multiplication_factor", 1) or 1
                expected = (current_kwh - previous_kwh) * Decimal(str(mf))
                if abs(expected - kwh_consumption) > 1:
                    result.warnings.append(
                        f"KWH consumption mismatch: calculated {expected}, reported {kwh_consumption}"
                    )

        # KVAH readings
        current_kvah = fields.get("current_kvah_reading")
        previous_kvah = fields.get("previous_kvah_reading")
        if current_kvah is not None and previous_kvah is not None:
            if current_kvah < previous_kvah:
                result.warnings.append(
                    "Current KVAH reading less than previous (meter rollover?)"
                )

        # Demand values
        billing_demand_kw = fields.get("billing_demand_kw")
        contracted_demand_kw = fields.get("contracted_demand_kw")

        if billing_demand_kw and contracted_demand_kw:
            if billing_demand_kw < contracted_demand_kw * Decimal("0.5"):
                result.warnings.append(
                    "Billing demand is less than 50% of contracted demand"
                )

    def _validate_charges(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> None:
        """Validate charge amounts."""
        energy_charges = fields.get("energy_charges")
        demand_charges = fields.get("demand_charges")
        current_bill = fields.get("current_bill_amount")

        # Basic sanity checks
        if energy_charges is not None and energy_charges < 0:
            result.warnings.append("Energy charges is negative")

        if demand_charges is not None and demand_charges < 0:
            result.warnings.append("Demand charges is negative")

        # PF penalty and incentive are mutually exclusive
        pf_penalty = fields.get("pf_penalty", 0) or 0
        pf_incentive = fields.get("pf_incentive", 0) or 0
        if pf_penalty > 0 and pf_incentive > 0:
            result.warnings.append(
                "Both PF penalty and incentive are non-zero"
            )

        # Power factor range check
        avg_pf = fields.get("average_power_factor")
        if avg_pf is not None:
            if avg_pf > 1.0:
                result.errors.append(f"Power factor > 1.0: {avg_pf}")
            elif avg_pf < 0.5:
                result.warnings.append(f"Very low power factor: {avg_pf}")

    def _validate_totals(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> None:
        """Validate bill totals and amounts."""
        current_bill = fields.get("current_bill_amount")
        total_payable = fields.get("total_amount_payable")
        previous_balance = fields.get("previous_balance_bf", 0) or 0

        # Total payable should roughly equal current + arrears - payments
        if current_bill is not None and total_payable is not None:
            # Allow some tolerance for various adjustments
            min_expected = current_bill + previous_balance - Decimal("1000")
            max_expected = current_bill + previous_balance + Decimal("100000")

            if total_payable < min_expected:
                result.warnings.append(
                    f"Total payable ({total_payable}) seems too low for current bill ({current_bill})"
                )

        # Amount after due date should be higher than total payable
        amount_after_due = fields.get("amount_after_due_date")
        if amount_after_due is not None and total_payable is not None:
            if amount_after_due < total_payable:
                result.warnings.append(
                    "Amount after due date is less than total payable"
                )

    def _validate_tod_data(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> None:
        """Validate Time-of-Day (TOD) consumption data."""
        # Sum of TOD KWH should roughly equal total KWH
        tod_slots = [
            "tod_kwh_0000_0600",
            "tod_kwh_0600_0900",
            "tod_kwh_0900_1200",
            "tod_kwh_1200_1800",
            "tod_kwh_1800_2200",
            "tod_kwh_2200_2400",
        ]

        tod_sum = Decimal("0")
        tod_found = False

        for slot in tod_slots:
            value = fields.get(slot)
            if value is not None:
                tod_found = True
                tod_sum += value

        if tod_found:
            total_kwh = fields.get("kwh_consumption")
            if total_kwh is not None:
                # Allow 5% tolerance for rounding
                tolerance = total_kwh * Decimal("0.05")
                if abs(tod_sum - total_kwh) > tolerance:
                    result.warnings.append(
                        f"TOD KWH sum ({tod_sum}) differs from total KWH ({total_kwh})"
                    )

    def _calculate_confidence(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> float:
        """Calculate confidence score based on data quality.

        The confidence score reflects extraction quality based on:
        1. No missing required fields (critical)
        2. No validation errors
        3. Minimal warnings
        4. Good field population ratio

        Args:
            fields: Parsed fields
            result: Validation result so far

        Returns:
            Confidence score between 0.0 and 1.0
        """
        score = 1.0

        # Deduct for missing required fields (critical)
        score -= len(result.missing_required) * 0.15

        # Deduct for errors
        score -= len(result.errors) * 0.10

        # Deduct for warnings (minor)
        score -= len(result.warnings) * 0.03

        # Calculate field population based on ACTUAL extracted fields
        # Our HT Industrial extractor targets ~150 fields from the PDF
        # Not all 218 defined fields exist in every bill type
        EXPECTED_FIELDS_FOR_HT_BILL = 150

        # Count non-None fields (excluding metadata fields)
        metadata_fields = {"bill_id", "extractor_used", "raw_text_length"}
        populated_fields = sum(
            1 for k, v in fields.items()
            if v is not None and k not in metadata_fields
        )

        # Field population ratio based on expected fields for this bill type
        population_ratio = min(1.0, populated_fields / EXPECTED_FIELDS_FOR_HT_BILL)

        # Weighted scoring:
        # - 60% based on validation quality (errors/warnings)
        # - 40% based on field population
        score = score * 0.6 + population_ratio * 0.4

        # Clamp to valid range
        return max(0.0, min(1.0, score))

    def get_summary(
        self, fields: Dict[str, Any], result: ValidationResult
    ) -> dict:
        """Get a summary of the parsed bill.

        Args:
            fields: Parsed fields
            result: Validation result

        Returns:
            Summary dictionary
        """
        return {
            "consumer_no": fields.get("consumer_no"),
            "consumer_name": fields.get("consumer_name"),
            "bill_date": (
                fields.get("bill_date").isoformat()
                if isinstance(fields.get("bill_date"), datetime)
                else None
            ),
            "bill_month_year": fields.get("bill_month_year"),
            "total_amount_payable": float(fields.get("total_amount_payable", 0) or 0),
            "due_date": (
                fields.get("due_date").isoformat()
                if isinstance(fields.get("due_date"), datetime)
                else None
            ),
            "kwh_consumption": float(fields.get("kwh_consumption", 0) or 0),
            "validation_status": result.status,
            "confidence_score": result.confidence_score,
            "fields_populated": sum(
                1 for f in BILL_FIELDS if f.name in fields and fields[f.name] is not None
            ),
            "total_fields": len(BILL_FIELDS),
        }
