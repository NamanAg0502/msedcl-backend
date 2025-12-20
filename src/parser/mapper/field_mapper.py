"""Field mapper for extracting structured data from PDF text."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

import structlog

from src.parser.extractor.base import ExtractionResult
from src.parser.mapper.field_definitions import (
    BILL_FIELDS,
    FIELD_BY_NAME,
    FieldDefinition,
    FieldType,
)


class FieldMapper:
    """Maps extracted PDF content to structured bill fields.

    Uses pattern matching and table extraction to locate
    and parse field values from raw text content.
    """

    def __init__(self):
        self.log = structlog.get_logger(__name__)

    def map_fields(
        self, extraction_result: ExtractionResult
    ) -> Tuple[Dict[str, Any], List[str]]:
        """Map extracted content to bill fields.

        Args:
            extraction_result: Result from PDF extractor

        Returns:
            Tuple of (field_dict, extraction_errors)
        """
        fields: Dict[str, Any] = {}
        errors: List[str] = []

        # Get combined text for pattern matching
        all_text = extraction_result.get_all_text()

        # Also try markdown if available
        markdown_text = extraction_result.markdown or ""

        # Process each field definition
        for field_def in BILL_FIELDS:
            try:
                value, error = self._extract_field(
                    field_def, all_text, markdown_text, extraction_result.tables
                )

                if value is not None:
                    fields[field_def.name] = value
                elif error:
                    errors.append(error)

            except Exception as e:
                error_msg = f"Error extracting {field_def.name}: {str(e)}"
                self.log.warning(error_msg)
                errors.append(error_msg)

        self.log.info(
            "Field mapping complete",
            fields_found=len(fields),
            total_fields=len(BILL_FIELDS),
            errors_count=len(errors),
        )

        return fields, errors

    def _extract_field(
        self,
        field_def: FieldDefinition,
        text: str,
        markdown: str,
        tables: List[List[List[str]]],
    ) -> Tuple[Optional[Any], Optional[str]]:
        """Extract a single field value.

        Args:
            field_def: Field definition with patterns
            text: Raw text content
            markdown: Markdown content
            tables: Extracted tables

        Returns:
            Tuple of (parsed_value, error_message)
        """
        raw_value = None

        # Try patterns on both text and markdown
        for pattern in field_def.patterns:
            # Try on raw text
            match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
            if match:
                raw_value = match.group(1).strip()
                break

            # Try on markdown
            if markdown:
                match = re.search(pattern, markdown, re.IGNORECASE | re.MULTILINE)
                if match:
                    raw_value = match.group(1).strip()
                    break

        # If not found in text, try table search
        if raw_value is None and field_def.table_location:
            raw_value = self._search_tables(field_def, tables)

        # If still not found
        if raw_value is None:
            if field_def.required:
                return None, f"Required field not found: {field_def.display_name}"
            return None, None

        # Parse the value based on field type
        parsed_value, parse_error = self._parse_value(raw_value, field_def)

        if parse_error:
            return None, f"{field_def.display_name}: {parse_error}"

        return parsed_value, None

    def _search_tables(
        self, field_def: FieldDefinition, tables: List[List[List[str]]]
    ) -> Optional[str]:
        """Search for field value in extracted tables.

        Args:
            field_def: Field definition
            tables: List of tables (each table is list of rows)

        Returns:
            Found value or None
        """
        if not tables:
            return None

        # Search by display name or patterns in table cells
        search_terms = [field_def.display_name.lower()]
        for pattern in field_def.patterns:
            # Extract literal parts of pattern for searching
            literal = re.sub(r"[\[\]().*+?\\{}|^$]", "", pattern)
            if literal:
                search_terms.append(literal.lower())

        for table in tables:
            for row_idx, row in enumerate(table):
                for col_idx, cell in enumerate(row):
                    cell_lower = cell.lower().strip()

                    # Check if this cell contains our field label
                    for term in search_terms:
                        if term in cell_lower:
                            # Value is likely in next column or next row
                            value = self._get_adjacent_value(
                                table, row_idx, col_idx
                            )
                            if value:
                                return value

        return None

    def _get_adjacent_value(
        self, table: List[List[str]], row_idx: int, col_idx: int
    ) -> Optional[str]:
        """Get value from adjacent cell (right or below).

        Args:
            table: Table data
            row_idx: Current row index
            col_idx: Current column index

        Returns:
            Adjacent value or None
        """
        # Try cell to the right
        if col_idx + 1 < len(table[row_idx]):
            value = table[row_idx][col_idx + 1].strip()
            if value and not self._is_label(value):
                return value

        # Try cell below
        if row_idx + 1 < len(table):
            if col_idx < len(table[row_idx + 1]):
                value = table[row_idx + 1][col_idx].strip()
                if value and not self._is_label(value):
                    return value

        return None

    def _is_label(self, value: str) -> bool:
        """Check if value looks like a label rather than data."""
        # Labels typically end with : or contain only text
        if value.endswith(":"):
            return True
        # If it contains numbers, probably data
        if re.search(r"\d", value):
            return False
        # Short all-caps text is likely a label
        if value.isupper() and len(value) < 30:
            return True
        return False

    def _parse_value(
        self, raw_value: str, field_def: FieldDefinition
    ) -> Tuple[Any, Optional[str]]:
        """Parse raw string value to appropriate type.

        Args:
            raw_value: Raw extracted string
            field_def: Field definition with type info

        Returns:
            Tuple of (parsed_value, error_message)
        """
        if not raw_value:
            return None, None

        try:
            if field_def.field_type == FieldType.STRING:
                return raw_value, None

            elif field_def.field_type == FieldType.INTEGER:
                # Remove commas and whitespace
                clean_value = re.sub(r"[,\s]", "", raw_value)
                return int(clean_value), None

            elif field_def.field_type == FieldType.DECIMAL:
                # Remove commas and whitespace
                clean_value = re.sub(r"[,\s]", "", raw_value)
                # Handle negative values in parentheses
                if clean_value.startswith("(") and clean_value.endswith(")"):
                    clean_value = "-" + clean_value[1:-1]
                return Decimal(clean_value), None

            elif field_def.field_type == FieldType.DATE:
                return self._parse_date(raw_value), None

            elif field_def.field_type == FieldType.BOOLEAN:
                return raw_value.lower() in ("yes", "true", "y", "1"), None

            else:
                return raw_value, None

        except (ValueError, InvalidOperation) as e:
            return None, f"Parse error: {str(e)}"

    def _parse_date(self, value: str) -> Optional[datetime]:
        """Parse date string to datetime.

        Args:
            value: Date string in various formats

        Returns:
            Parsed datetime or None
        """
        date_formats = [
            "%d-%m-%Y",
            "%d/%m/%Y",
            "%d.%m.%Y",
            "%Y-%m-%d",
            "%d-%b-%Y",
            "%d %b %Y",
            "%d-%B-%Y",
            "%d %B %Y",
        ]

        for fmt in date_formats:
            try:
                return datetime.strptime(value.strip(), fmt)
            except ValueError:
                continue

        # Log warning for unparseable date
        self.log.warning("Could not parse date", value=value)
        return None

    def get_field_value(
        self, fields: Dict[str, Any], field_name: str, default: Any = None
    ) -> Any:
        """Get field value with optional default.

        Args:
            fields: Parsed fields dictionary
            field_name: Field name to retrieve
            default: Default value if not found

        Returns:
            Field value or default
        """
        return fields.get(field_name, default)

    def get_required_fields_missing(
        self, fields: Dict[str, Any]
    ) -> List[FieldDefinition]:
        """Get list of required fields that are missing.

        Args:
            fields: Parsed fields dictionary

        Returns:
            List of missing required field definitions
        """
        missing = []
        for field_def in BILL_FIELDS:
            if field_def.required and field_def.name not in fields:
                missing.append(field_def)
        return missing

    def fields_to_csv_row(
        self, fields: Dict[str, Any], include_headers: bool = False
    ) -> List[str]:
        """Convert fields to CSV row in defined order.

        Args:
            fields: Parsed fields dictionary
            include_headers: If True, return header row instead

        Returns:
            List of values in field order
        """
        if include_headers:
            return [f.display_name for f in BILL_FIELDS]

        return [
            self._format_for_csv(fields.get(f.name), f.field_type)
            for f in BILL_FIELDS
        ]

    def _format_for_csv(self, value: Any, field_type: FieldType) -> str:
        """Format value for CSV output.

        Args:
            value: Field value
            field_type: Field type

        Returns:
            String formatted for CSV
        """
        if value is None:
            return ""

        if field_type == FieldType.DATE and isinstance(value, datetime):
            return value.strftime("%d-%m-%Y")

        if field_type == FieldType.DECIMAL and isinstance(value, Decimal):
            return str(value)

        return str(value)
