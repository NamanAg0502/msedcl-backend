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
