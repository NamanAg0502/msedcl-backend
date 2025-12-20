"""BillParsedData V2 model using JSONB for logical groupings.

Uses JSONB columns for related field groups instead of 218 individual columns.

Benefits:
- Faster queries (smaller row size)
- Easier schema evolution
- More flexible field additions
- Better alignment with document-oriented parsing

Indexed columns (frequently queried):
- bill_id, consumer_no, bill_month_of, validation_status
- total_current_bill, due_date, bill_date

JSONB sections:
- consumer_details: Consumer info (name, address, meter, etc.)
- meter_readings: Current, previous, difference readings
- consumption: Consumption breakdown (kWh, kVAh, etc.)
- tod_zones: Time-of-Day zone data
- charges: All charge types (energy, demand, wheeling, etc.)
- electricity_duty: ED breakdown by category
- solar_data: Solar tariff and banking data
- payment_info: Payment dates, amounts, DPC
- metadata: Parser info, validation, timestamps
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from src.core.config import settings
from src.db.base import Base


class BillParsedDataV2(Base):
    """Parsed bill data with JSONB sections for related fields."""

    __tablename__ = "bill_parsed_data_v2"
    __table_args__ = (
        # Composite indexes for common queries
        Index("ix_parsed_v2_consumer_month", "consumer_no", "bill_month_of"),
        Index("ix_parsed_v2_validation", "validation_status", "parsed_at"),
        {"schema": settings.DATABASE_SCHEMA}
        if settings.DATABASE_SCHEMA != "public"
        else {},
    )

    # Primary key
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Foreign key to bills table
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

    # =========================================================================
    # Indexed columns (frequently queried fields)
    # =========================================================================

    # Consumer identification
    consumer_no = Column(String(50), nullable=True, index=True)

    # Bill period
    bill_month_of = Column(String(50), nullable=True, index=True)
    bill_date = Column(Date, nullable=True, index=True)
    due_date = Column(Date, nullable=True, index=True)

    # Financial totals (most queried)
    total_current_bill = Column(Numeric(14, 2), nullable=True, index=True)
    total_bill_rounded = Column(Numeric(14, 2), nullable=True)

    # Consumption totals
    total_consumption_kwh = Column(Numeric(14, 3), nullable=True)
    total_consumption_kvah = Column(Numeric(14, 3), nullable=True)

    # Power factor
    avg_pf = Column(Numeric(6, 4), nullable=True)
    billed_pf = Column(Numeric(6, 4), nullable=True)

    # Demand
    billed_demand_kva = Column(Numeric(12, 2), nullable=True)

    # Validation
    validation_status = Column(
        String(20), default="pending", nullable=False, index=True
    )
    parser_used = Column(String(50), nullable=True)
    parsed_at = Column(DateTime(timezone=True), nullable=True)

    # =========================================================================
    # JSONB sections for grouped data
    # =========================================================================

    # Consumer details: name, address, meter, tariff, etc.
    consumer_details = Column(JSONB, nullable=True, default=dict)
    """
    {
        "consumer_name": str,
        "address": str,
        "village": str,
        "pincode": str,
        "email_id": str,
        "mobile_no": str,
        "activity": str,
        "meter_no": str,
        "sanctioned_load_kw": float,
        "connected_load_kw": float,
        "contract_demand_kva": float,
        "con_demand_40_percent": float,
        "con_demand_50_percent": float,
        "con_demand_60_percent": float,
        "tariff": str,
        "seasonal": str,
        "urban_rural_flag": str,
        "express_feeder_flag": str,
        "feeder_voltage_kv": float,
        "dtc": str,
        "pc_mr_route_seq": str,
        "bu": str,
        "pc": str,
        "date_of_connection": str (ISO date),
        "category": str,
        "gstin": str,
        "supply_at": str,
        "elec_duty": str,
        "pan": str,
        "circle": str,
        "division": str,
        "sub_division": str
    }
    """

    # Security deposit info
    security_info = Column(JSONB, nullable=True, default=dict)
    """
    {
        "prev_highest_month": str,
        "prev_highest_bill_demand_kva": float,
        "security_deposit_held": float,
        "bank_guarantee": float,
        "addl_sd_demanded": float,
        "sd_arrears": float
    }
    """

    # TOD zones data (all 4 zones)
    tod_zones = Column(JSONB, nullable=True, default=dict)
    """
    {
        "zone1": {"rate": float, "units": float, "demand": float, "charges": float},
        "zone2": {"rate": float, "units": float, "demand": float, "charges": float},
        "zone3": {"rate": float, "units": float, "demand": float, "charges": float},
        "zone4": {"rate": float, "units": float, "demand": float, "charges": float}
    }
    """

    # Meter readings (current, previous, difference, MF)
    meter_readings = Column(JSONB, nullable=True, default=dict)
    """
    {
        "current": {
            "date": str (ISO date),
            "kwh": float, "kvah": float,
            "rkvah_lag": float, "rkvah_lead": float,
            "kw_md": float, "kva_md": float
        },
        "previous": {
            "date": str (ISO date),
            "kwh": float, "kvah": float,
            "rkvah_lag": float, "rkvah_lead": float,
            "kw_md": float, "kva_md": float
        },
        "difference": {
            "kwh": float, "kvah": float,
            "rkvah_lag": float, "rkvah_lead": float,
            "kw_md": float, "kva_md": float
        },
        "multiplying_factor": {
            "kwh": float, "kvah": float,
            "rkvah_lag": float, "rkvah_lead": float,
            "kw_md": float, "kva_md": float
        }
    }
    """

    # Consumption breakdown
    consumption = Column(JSONB, nullable=True, default=dict)
    """
    {
        "base": {"kwh": float, "kvah": float, "rkvah_lag": float, "rkvah_lead": float, "kw_md": float, "kva_md": float},
        "lt_metering": {"kwh": float, "kvah": float, "rkvah_lag": float, "rkvah_lead": float, "kw_md": float, "kva_md": float},
        "adjustment": {"kwh": float, "kvah": float, "rkvah_lag": float, "rkvah_lead": float, "kw_md": float, "kva_md": float},
        "assessed": {"kwh": float, "kvah": float, "rkvah_lag": float, "rkvah_lead": float, "kw_md": float, "kva_md": float},
        "total": {"kwh": float, "kvah": float, "rkvah_lag": float, "rkvah_lead": float, "kw_md": float, "kva_md": float},
        "billing_demand": {"kva": float, "rate": float},
        "power_factor": {"assessed": float, "average": float, "billed": float},
        "load_factor": float
    }
    """

    # All charges breakdown
    charges = Column(JSONB, nullable=True, default=dict)
    """
    {
        "demand_charges": float,
        "wheeling": {"charges": float, "rate": float},
        "energy": {"total": float, "industrial": {...}, "residential": {...}, "commercial": {...}},
        "tod_tariff_ec": float,
        "fac": {"charges": float, "rate": float},
        "electricity_duty": float,
        "other_charges": float,
        "tax_on_sale": {"amount": float, "rate": float},
        "pf_penal_charges": float,
        "charges_excess_demand": float,
        "nddf_benefits": float,
        "debit_bill_adjustment": float,
        "prompt_payment_discount": float,
        "load_factor_incentive": float,
        "incremental_consumption_rebate": float,
        "bulk_consumption_rebate": float,
        "tax_collection_at_source": float,
        "region_subsidy": float,
        "textile_subsidy": float,
        "govt_subsidy": float
    }
    """

    # Electricity duty breakdown
    electricity_duty = Column(JSONB, nullable=True, default=dict)
    """
    {
        "industrial": {"base": float, "rate": float, "amount": float},
        "residential": {"base": float, "rate": float, "amount": float},
        "commercial": {"base": float, "rate": float, "amount": float}
    }
    """

    # Solar tariff data
    solar_data = Column(JSONB, nullable=True, default=dict)
    """
    {
        "export_meter_no": str,
        "gen_meter_no": str,
        "slots": {
            "a": {"import": {...}, "export": {...}, "gen": {...}},
            "b": {"import": {...}, "export": {...}, "gen": {...}},
            "c": {"import": {...}, "export": {...}, "gen": {...}},
            "d": {"import": {...}, "export": {...}, "gen": {...}},
            "total": {"import": {...}, "export": {...}, "gen": {...}}
        },
        "banking": {
            "offset_units": float,
            "previous_banked": float,
            "current_banked": float,
            "banking_charge_unit": float,
            "billed_units": float
        }
    }
    """

    # Payment information
    payment_info = Column(JSONB, nullable=True, default=dict)
    """
    {
        "current_interest": float,
        "principal_arrears": float,
        "interest_arrears": float,
        "delayed_payment_charges": float,
        "payment_dates": {
            "bill_date": {"date": str, "amount": float},
            "due_date": {"date": str, "amount": float},
            "if_paid_upto": {"date": str, "amount": float},
            "if_paid_after": {"date": str, "amount": float}
        },
        "last_receipt_no_date": str,
        "last_month_payment": float,
        "amount_in_words": str,
        "message": str
    }
    """

    # Validation issues and raw extraction data
    validation_data = Column(JSONB, nullable=True, default=dict)
    """
    {
        "issues": [{"field": str, "issue": str, "severity": str}],
        "confidence_scores": {"field": float},
        "raw_extractions": {"field": str},
        "extraction_warnings": [str]
    }
    """

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    def __repr__(self) -> str:
        return f"<BillParsedDataV2 bill_id={self.bill_id}>"

    def to_dict(self) -> Dict[str, Any]:
        """Convert model to dictionary."""
        result = {}

        # Add scalar columns
        for col in [
            "id",
            "bill_id",
            "consumer_no",
            "bill_month_of",
            "bill_date",
            "due_date",
            "total_current_bill",
            "total_bill_rounded",
            "total_consumption_kwh",
            "total_consumption_kvah",
            "avg_pf",
            "billed_pf",
            "billed_demand_kva",
            "validation_status",
            "parser_used",
            "parsed_at",
            "created_at",
            "updated_at",
        ]:
            value = getattr(self, col, None)
            if isinstance(value, (date, datetime)):
                result[col] = value.isoformat() if value else None
            elif isinstance(value, Decimal):
                result[col] = float(value) if value else None
            elif isinstance(value, uuid.UUID):
                result[col] = str(value) if value else None
            else:
                result[col] = value

        # Add JSONB columns
        for col in [
            "consumer_details",
            "security_info",
            "tod_zones",
            "meter_readings",
            "consumption",
            "charges",
            "electricity_duty",
            "solar_data",
            "payment_info",
            "validation_data",
        ]:
            result[col] = getattr(self, col, None) or {}

        return result

    def to_flat_dict(self) -> Dict[str, Any]:
        """Convert model to flat dictionary (for CSV export compatibility).

        Flattens JSONB fields into individual columns with prefixes.
        """
        result = self.to_dict()
        flat = {}

        # Keep scalar fields as-is
        scalar_fields = [
            "id",
            "bill_id",
            "consumer_no",
            "bill_month_of",
            "bill_date",
            "due_date",
            "total_current_bill",
            "total_bill_rounded",
            "total_consumption_kwh",
            "total_consumption_kvah",
            "avg_pf",
            "billed_pf",
            "billed_demand_kva",
            "validation_status",
            "parser_used",
            "parsed_at",
            "created_at",
            "updated_at",
        ]

        for field in scalar_fields:
            flat[field] = result.get(field)

        # Flatten JSONB fields
        for jsonb_field in [
            "consumer_details",
            "security_info",
            "tod_zones",
            "meter_readings",
            "consumption",
            "charges",
            "electricity_duty",
            "solar_data",
            "payment_info",
        ]:
            jsonb_data = result.get(jsonb_field, {})
            if jsonb_data:
                flat.update(self._flatten_dict(jsonb_data, prefix=jsonb_field))

        return flat

    def _flatten_dict(self, d: dict, prefix: str = "") -> Dict[str, Any]:
        """Recursively flatten a nested dictionary."""
        items = {}
        for key, value in d.items():
            new_key = f"{prefix}_{key}" if prefix else key
            if isinstance(value, dict):
                items.update(self._flatten_dict(value, new_key))
            else:
                items[new_key] = value
        return items

    @classmethod
    def from_v1(cls, v1_data: "BillParsedData") -> "BillParsedDataV2":
        """Convert from V1 (218-column) model to V2 (JSONB) model.

        Args:
            v1_data: BillParsedData V1 instance

        Returns:
            BillParsedDataV2 instance
        """
        v2 = cls()
        v2.id = v1_data.id
        v2.bill_id = v1_data.bill_id

        # Copy indexed fields directly
        v2.consumer_no = v1_data.consumer_no
        v2.bill_month_of = v1_data.bill_month_of
        v2.bill_date = v1_data.bill_date
        v2.due_date = v1_data.due_date
        v2.total_current_bill = v1_data.total_current_bill
        v2.total_bill_rounded = v1_data.total_bill_rounded
        v2.total_consumption_kwh = v1_data.total_consumption_kwh
        v2.total_consumption_kvah = v1_data.total_consumption_kvah
        v2.avg_pf = v1_data.avg_pf
        v2.billed_pf = v1_data.billed_pf
        v2.billed_demand_kva = v1_data.billed_demand_kva
        v2.validation_status = v1_data.validation_status
        v2.parser_used = v1_data.parser_used
        v2.parsed_at = v1_data.parsed_at

        # Build JSONB sections from V1 columns
        v2.consumer_details = cls._build_consumer_details(v1_data)
        v2.security_info = cls._build_security_info(v1_data)
        v2.tod_zones = cls._build_tod_zones(v1_data)
        v2.meter_readings = cls._build_meter_readings(v1_data)
        v2.consumption = cls._build_consumption(v1_data)
        v2.charges = cls._build_charges(v1_data)
        v2.electricity_duty = cls._build_electricity_duty(v1_data)
        v2.solar_data = cls._build_solar_data(v1_data)
        v2.payment_info = cls._build_payment_info(v1_data)
        v2.validation_data = (
            {"issues": v1_data.validation_issues} if v1_data.validation_issues else {}
        )

        return v2

    @staticmethod
    def _to_float(val) -> Optional[float]:
        """Convert Decimal to float, handling None."""
        if val is None:
            return None
        return float(val)

    @staticmethod
    def _to_str(val) -> Optional[str]:
        """Convert date to string, handling None."""
        if val is None:
            return None
        if isinstance(val, (date, datetime)):
            return val.isoformat()
        return str(val)

    @classmethod
    def _build_consumer_details(cls, v1) -> dict:
        return {
            "consumer_name": v1.consumer_name,
            "address": v1.address,
            "village": v1.village,
            "pincode": v1.pincode,
            "email_id": v1.email_id,
            "mobile_no": v1.mobile_no,
            "activity": v1.activity,
            "meter_no": v1.meter_no,
            "sanctioned_load_kw": cls._to_float(v1.sanctioned_load_kw),
            "connected_load_kw": cls._to_float(v1.connected_load_kw),
            "contract_demand_kva": cls._to_float(v1.contract_demand_kva),
            "tariff": v1.tariff,
            "seasonal": v1.seasonal,
            "urban_rural_flag": v1.urban_rural_flag,
            "category": v1.category,
            "circle": v1.circle,
            "division": v1.division,
            "sub_division": v1.sub_division,
        }

    @classmethod
    def _build_security_info(cls, v1) -> dict:
        return {
            "prev_highest_month": v1.prev_highest_month,
            "prev_highest_bill_demand_kva": cls._to_float(
                v1.prev_highest_bill_demand_kva
            ),
            "security_deposit_held": cls._to_float(v1.security_deposit_held),
            "bank_guarantee": cls._to_float(v1.bank_guarantee),
            "addl_sd_demanded": cls._to_float(v1.addl_sd_demanded),
            "sd_arrears": cls._to_float(v1.sd_arrears),
        }

    @classmethod
    def _build_tod_zones(cls, v1) -> dict:
        return {
            "zone1": {
                "rate": cls._to_float(v1.tod_zone1_rate),
                "units": cls._to_float(v1.tod_zone1_units),
                "demand": cls._to_float(v1.tod_zone1_demand),
                "charges": cls._to_float(v1.tod_zone1_charges),
            },
            "zone2": {
                "rate": cls._to_float(v1.tod_zone2_rate),
                "units": cls._to_float(v1.tod_zone2_units),
                "demand": cls._to_float(v1.tod_zone2_demand),
                "charges": cls._to_float(v1.tod_zone2_charges),
            },
            "zone3": {
                "rate": cls._to_float(v1.tod_zone3_rate),
                "units": cls._to_float(v1.tod_zone3_units),
                "demand": cls._to_float(v1.tod_zone3_demand),
                "charges": cls._to_float(v1.tod_zone3_charges),
            },
            "zone4": {
                "rate": cls._to_float(v1.tod_zone4_rate),
                "units": cls._to_float(v1.tod_zone4_units),
                "demand": cls._to_float(v1.tod_zone4_demand),
                "charges": cls._to_float(v1.tod_zone4_charges),
            },
        }

    @classmethod
    def _build_meter_readings(cls, v1) -> dict:
        return {
            "current": {
                "date": cls._to_str(v1.reading_date_current),
                "kwh": cls._to_float(v1.reading_current_kwh),
                "kvah": cls._to_float(v1.reading_current_kvah),
                "rkvah_lag": cls._to_float(v1.reading_current_rkvah_lag),
                "rkvah_lead": cls._to_float(v1.reading_current_rkvah_lead),
                "kw_md": cls._to_float(v1.reading_current_kw_md),
                "kva_md": cls._to_float(v1.reading_current_kva_md),
            },
            "previous": {
                "date": cls._to_str(v1.reading_date_previous),
                "kwh": cls._to_float(v1.reading_previous_kwh),
                "kvah": cls._to_float(v1.reading_previous_kvah),
                "rkvah_lag": cls._to_float(v1.reading_previous_rkvah_lag),
                "rkvah_lead": cls._to_float(v1.reading_previous_rkvah_lead),
                "kw_md": cls._to_float(v1.reading_previous_kw_md),
                "kva_md": cls._to_float(v1.reading_previous_kva_md),
            },
            "difference": {
                "kwh": cls._to_float(v1.difference_kwh),
                "kvah": cls._to_float(v1.difference_kvah),
                "rkvah_lag": cls._to_float(v1.difference_rkvah_lag),
                "rkvah_lead": cls._to_float(v1.difference_rkvah_lead),
                "kw_md": cls._to_float(v1.difference_kw_md),
                "kva_md": cls._to_float(v1.difference_kva_md),
            },
            "multiplying_factor": {
                "kwh": cls._to_float(v1.mf_kwh),
                "kvah": cls._to_float(v1.mf_kvah),
                "rkvah_lag": cls._to_float(v1.mf_rkvah_lag),
                "rkvah_lead": cls._to_float(v1.mf_rkvah_lead),
                "kw_md": cls._to_float(v1.mf_kw_md),
                "kva_md": cls._to_float(v1.mf_kva_md),
            },
        }

    @classmethod
    def _build_consumption(cls, v1) -> dict:
        return {
            "base": {
                "kwh": cls._to_float(v1.consumption_kwh),
                "kvah": cls._to_float(v1.consumption_kvah),
            },
            "total": {
                "kwh": cls._to_float(v1.total_consumption_kwh),
                "kvah": cls._to_float(v1.total_consumption_kvah),
            },
        }

    @classmethod
    def _build_charges(cls, v1) -> dict:
        return {
            "demand_charges": cls._to_float(v1.demand_charges),
            "wheeling_charges": cls._to_float(v1.wheeling_charges),
            "energy_charges": cls._to_float(v1.energy_charges),
            "tod_tariff_ec": cls._to_float(v1.tod_tariff_ec),
            "fac": cls._to_float(v1.fac),
            "electricity_duty": cls._to_float(v1.electricity_duty),
            "other_charges": cls._to_float(v1.other_charges),
            "tax_on_sale": cls._to_float(v1.tax_on_sale),
            "pf_penal_charges": cls._to_float(v1.pf_penal_charges),
        }

    @classmethod
    def _build_electricity_duty(cls, v1) -> dict:
        return {
            "industrial": {
                "base": cls._to_float(v1.ed_industrial_base),
                "rate": cls._to_float(v1.ed_industrial_rate),
                "amount": cls._to_float(v1.ed_industrial_amount),
            },
            "residential": {
                "base": cls._to_float(v1.ed_residential_base),
                "rate": cls._to_float(v1.ed_residential_rate),
                "amount": cls._to_float(v1.ed_residential_amount),
            },
            "commercial": {
                "base": cls._to_float(v1.ed_commercial_base),
                "rate": cls._to_float(v1.ed_commercial_rate),
                "amount": cls._to_float(v1.ed_commercial_amount),
            },
        }

    @classmethod
    def _build_solar_data(cls, v1) -> dict:
        return {
            "export_meter_no": v1.solar_export_meter_no,
            "gen_meter_no": v1.solar_gen_meter_no,
            "banking": {
                "offset_units": cls._to_float(v1.offset_units),
                "previous_banked": cls._to_float(v1.previous_banked),
                "current_banked": cls._to_float(v1.current_banked),
                "billed_units": cls._to_float(v1.billed_units),
            },
        }

    @classmethod
    def _build_payment_info(cls, v1) -> dict:
        return {
            "current_interest": cls._to_float(v1.current_interest),
            "principal_arrears": cls._to_float(v1.principal_arrears),
            "interest_arrears": cls._to_float(v1.interest_arrears),
            "delayed_payment_charges": cls._to_float(v1.delayed_payment_charges),
            "last_receipt_no_date": v1.last_receipt_no_date,
            "last_month_payment": cls._to_float(v1.last_month_payment),
            "amount_in_words": v1.amount_in_words,
            "message": v1.message,
        }
