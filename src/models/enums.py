"""Database ENUMs for MSEDCL automation system"""

from enum import Enum as PyEnum


class ConsumerStatus(str, PyEnum):
    """Consumer status enumeration"""

    PENDING = "pending"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    FAILED = "failed"


class JobType(str, PyEnum):
    """Job type enumeration"""

    REGISTRATION = "registration"
    SYNC = "sync"
    PARSING = "parsing"


class ParsingStatus(str, PyEnum):
    """Bill parsing status enumeration"""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class JobStatus(str, PyEnum):
    """Job status enumeration"""

    PENDING = "pending"
    PROCESSING = "processing"
    WAITING_RETRY = "waiting_retry"
    COMPLETED = "completed"
    FAILED = "failed"
    FAILED_PERMANENT = "failed_permanent"


class ErrorType(str, PyEnum):
    """Error type enumeration"""

    TRANSIENT = "transient"
    SESSION = "session"
    CREDENTIAL = "credential"
    PORTAL = "portal"
    SYSTEM = "system"


class BillType(str, PyEnum):
    """Bill type enumeration for different tariff categories"""

    HT_INDUSTRIAL = "ht_industrial"  # HT-I A, HT-I B (High Tension Industrial)
    HT_COMMERCIAL = "ht_commercial"  # HT-II (High Tension Commercial)
    LT_INDUSTRIAL = "lt_industrial"  # LT Industrial
    LT_COMMERCIAL = "lt_commercial"  # LT Commercial/Shops
    LT_DOMESTIC = "lt_domestic"  # LT Domestic/Residential
    LT_AGRICULTURAL = "lt_agricultural"  # LT Agricultural
    UNKNOWN = "unknown"  # Unknown/Undetected type


class WorkflowStage(str, PyEnum):
    """Workflow stage enumeration for tracking job progress.

    Stages are prefixed by workflow type for clarity:
    - REG_* : Registration workflow stages
    - SYNC_* : Sync workflow stages
    - PARSE_* : Parsing workflow stages
    """

    # Registration workflow stages
    REG_STARTED = "reg_started"
    REG_PORTAL_REGISTERED = "reg_portal_registered"
    REG_LOGIN_COMPLETED = "reg_login_completed"
    REG_BILLS_DOWNLOADED = "reg_bills_downloaded"
    REG_BILLS_UPLOADED = "reg_bills_uploaded"
    REG_COMPLETED = "reg_completed"

    # Sync workflow stages
    SYNC_STARTED = "sync_started"
    SYNC_CHECK_PASSED = "sync_check_passed"
    SYNC_LOGIN_COMPLETED = "sync_login_completed"
    SYNC_BILL_DOWNLOADED = "sync_bill_downloaded"
    SYNC_BILL_UPLOADED = "sync_bill_uploaded"
    SYNC_PARSING_QUEUED = "sync_parsing_queued"
    SYNC_COMPLETED = "sync_completed"
    SYNC_SKIPPED = "sync_skipped"  # When sync not due (37-day check)

    # Parsing workflow stages
    PARSE_STARTED = "parse_started"
    PARSE_PDF_DOWNLOADED = "parse_pdf_downloaded"
    PARSE_PDF_EXTRACTED = "parse_pdf_extracted"
    PARSE_DATA_VALIDATED = "parse_data_validated"
    PARSE_DATA_STORED = "parse_data_stored"
    PARSE_COMPLETED = "parse_completed"
