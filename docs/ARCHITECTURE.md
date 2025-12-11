# MSEDCL Bill Automation - Architecture Documentation

**Last Updated:** December 7, 2025
**Version:** 2.0 (Modular Architecture)

---

## Overview

This system automates MSEDCL (Maharashtra State Electricity Distribution Co. Ltd.) bill management through web automation, providing registration, login, and bill synchronization services.

### Key Features

- Automated consumer registration on MSEDCL portal
- Automated bill synchronization (37-day cycle)
- Asynchronous job-based processing
- Multi-template bill PDF handling
- Secure credential management
- Session persistence
- Storage integration (Supabase/Cloudflare R2)

---

## Architecture Layers

The system follows a clean layered architecture with strict dependency flow:

```
┌─────────────────────────────────────────────────────────┐
│                     API Layer                            │
│              (FastAPI Routes)                            │
│  /jobs/registration, /jobs/sync, /consumers, /bills     │
└───────────────────────────┬─────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────┐
│                  Service Layer                           │
│            (Business Logic Only)                         │
│     ConsumerService, BillService, JobService            │
└───────────────────────────┬─────────────────────────────┘
                            │
┌───────────────────────────▼─────────────────────────────┐
│                 Workflow Layer                           │
│         (Orchestration & Coordination)                   │
│       RegistrationWorkflow, SyncWorkflow                 │
└───────────┬───────────────────────────┬─────────────────┘
            │                           │
┌───────────▼──────────┐   ┌───────────▼─────────────────┐
│  Automation Layer    │   │   Repository Layer          │
│  (Browser Actions)   │   │   (Data Access)             │
│  RegistrationAuto    │   │   ConsumerRepository        │
│  LoginAutomation     │   │   BillRepository            │
│  BillNavigation      │   │   JobRepository             │
│  TemplateDetector    │   │   StorageRepository         │
└──────────────────────┘   └──────────┬──────────────────┘
                                      │
                        ┌─────────────▼──────────────┐
                        │        Database            │
                        │    (PostgreSQL + Jobs)     │
                        └────────────────────────────┘
```

---

## Layer Details

### 1. API Layer (`src/api/routes/`)

**Responsibility:** HTTP request handling and validation

**Key Files:**
- `jobs.py` - Job creation endpoints (primary interface)
- `consumers.py` - Consumer resource management
- `bills.py` - Bill resource management

**Pattern:** RESTful + Job-based architecture

**Example:**
```python
POST /jobs/registration
{
  "consumer_number": "123456789012"
}

Response:
{
  "success": true,
  "job_id": "uuid",
  "message": "Registration job created"
}
```

---

### 2. Service Layer (`src/services/`)

**Responsibility:** Business logic and validation

**Key Files:**
- `consumer.py` - Consumer business logic
- `bill.py` - Bill business logic
- `job.py` - Job business logic

**Pattern:** Service + Repository

**Characteristics:**
- NO database queries (delegates to repositories)
- NO browser automation (delegates to workflows)
- ONLY business rules and validation

**Example:**
```python
class ConsumerService:
    def __init__(self, db: AsyncSession):
        self.repo = ConsumerRepository(db)

    async def create_consumer(self, data):
        # Business logic: check duplicates
        existing = await self.repo.get_by_consumer_number(data.consumer_number)
        if existing:
            raise DuplicateConsumerError()

        # Delegate data access to repository
        return await self.repo.create(data)
```

---

### 3. Repository Layer (`src/repositories/`)

**Responsibility:** Data access abstraction

**Key Files:**
- `consumer_repository.py` - Consumer CRUD operations
- `bill_repository.py` - Bill CRUD operations
- `job_repository.py` - Job CRUD operations
- `storage_repository.py` - Abstract storage (Supabase/R2)

**Pattern:** Repository Pattern

**Characteristics:**
- Encapsulates all database queries
- Returns domain models or dicts
- Swappable implementations (e.g., Supabase ↔ R2)

**Example:**
```python
class ConsumerRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, consumer_id: UUID) -> Optional[Consumer]:
        query = select(Consumer).where(Consumer.id == consumer_id)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()
```

---

### 4. Workflow Layer (`src/workflows/`)

**Responsibility:** Orchestration of complex business processes

**Key Files:**
- `registration.py` - Complete registration workflow
- `sync.py` - Bill synchronization workflow
- `base.py` - Base workflow class

**Pattern:** Orchestration Layer

**Characteristics:**
- Coordinates multiple automation steps
- Uses repositories for data persistence
- Uses automation classes for browser actions
- Handles retries and error recovery

**Example:**
```python
class RegistrationWorkflow:
    async def execute(self, consumer_number: str):
        # Step 1: Create DB record
        consumer = await self.consumer_repo.create(...)

        # Step 2: Portal registration
        await self.registration_automation.register(...)

        # Step 3: Login (same session)
        await self.login_automation.login(...)

        # Step 4: Download bills
        bills = await self._download_all_bills(...)

        # Step 5: Upload to storage
        await self._upload_and_save_bills(...)
```

---

### 5. Automation Layer (`src/automation/`)

**Responsibility:** Browser automation and portal interactions

**Key Modules:**

#### Portal Automation (`src/automation/portal/`)
- `registration_automation.py` - Registration flow
- `login_automation.py` - Login with CAPTCHA/OTP
- `bill_navigation.py` - Dashboard navigation
- `base_automation.py` - Common utilities

#### Bill Templates (`src/automation/bill_templates/`)
- `base.py` - Abstract strategy interface
- `pdf_viewer_strategy.py` - Chrome PDF viewer (Template A)
- `ht_energy_strategy.py` - HT bills (Template D)
- `detector.py` - Chain of Responsibility detector

#### Supporting Classes
- `browser.py` - Browser management
- `captcha.py` - CAPTCHA solving
- `otp.py` - OTP email parsing
- `session_manager.py` - Session persistence

**Pattern:** Strategy + Facade

**Characteristics:**
- Pure automation (no business logic)
- Stateless (accepts Page as parameter)
- Composable and reusable

---

## Design Patterns

### 1. Repository Pattern

**Purpose:** Separate data access from business logic

**Implementation:**
```
Service → Repository → Database
```

**Benefits:**
- Testable (mock repositories)
- Swappable storage backends
- Clean separation of concerns

---

### 2. Strategy Pattern

**Purpose:** Handle multiple bill PDF templates

**Implementation:**
```python
class BillTemplateStrategy(ABC):
    async def detect(self, page: Page) -> bool
    async def download(self, page: Page, ...) -> Path

class PDFViewerStrategy(BillTemplateStrategy):
    # Implements detection and download for Template A

class HTEnergyStrategy(BillTemplateStrategy):
    # Implements detection and download for Template D
```

**Benefits:**
- Extensible (add new templates without modifying existing code)
- Maintainable (each template is self-contained)

---

### 3. Facade Pattern

**Purpose:** Simplify complex browser automation

**Implementation:**
```python
class LoginAutomation:
    async def navigate_to_portal(self, page)
    async def fill_credentials(self, page, username, password)
    async def solve_captcha(self, page)
    async def generate_otp(self, page)
    async def submit_otp(self, page, otp)
```

**Benefits:**
- Hides complexity
- Reusable across workflows
- Easy to test

---

### 4. Job Queue Pattern

**Purpose:** Decouple API from long-running tasks

**Flow:**
```
1. API creates job record → Returns job_id
2. Worker picks job → Executes workflow
3. Worker updates job status → Client polls status
```

**Benefits:**
- Non-blocking API
- Retry failed jobs
- Scale workers independently

---

## Data Flow

### Registration Flow

```
POST /jobs/registration
    ↓
Create Consumer (PENDING) + REGISTRATION Job
    ↓
Worker picks job
    ↓
RegistrationWorkflow.execute()
    ├─ Portal Registration (RegistrationAutomation)
    ├─ Login (LoginAutomation, same session)
    ├─ Navigate to bills (BillNavigation)
    ├─ Download ALL bills (TemplateDetector)
    ├─ Upload to storage (StorageRepository)
    └─ Update Consumer status → ACTIVE
    ↓
Job status → COMPLETED
```

### Sync Flow

```
POST /jobs/sync
    ↓
Validate Consumer exists + Create SYNC Job
    ↓
Worker picks job
    ↓
SyncWorkflow.execute()
    ├─ Check 37-day cycle (skip if too early)
    ├─ Login (LoginAutomation)
    ├─ Navigate to bills (BillNavigation)
    ├─ Extract latest bill only
    ├─ Check if new (compare with last_bill_date)
    ├─ Download bill (TemplateDetector)
    ├─ Upload to storage (StorageRepository)
    └─ Update Consumer.last_bill_date
    ↓
Job status → COMPLETED
```

---

## Database Schema

### Core Tables

**consumers**
- `id` (UUID, PK)
- `msedcl_consumer_id` (String, unique)
- `login_name` (String, unique)
- `password_encrypted` (String)
- `email_assigned` (String)
- `status` (Enum: PENDING, REGISTERED, ACTIVE, FAILED)
- `last_bill_date` (Date, nullable)
- `last_sync_at` (Timestamp, nullable)

**bills**
- `id` (UUID, PK)
- `consumer_id` (UUID, FK → consumers)
- `bill_number` (String, unique)
- `bill_date` (Date)
- `due_date` (Date)
- `billing_period_start` (Date)
- `billing_period_end` (Date)
- `energy_charges` (Decimal)
- `fixed_charges` (Decimal)
- `taxes` (Decimal)
- `total_amount` (Decimal)
- `pdf_url` (String)
- `pdf_size` (Integer)
- `status` (String)

**jobs**
- `id` (UUID, PK)
- `type` (Enum: REGISTRATION, SYNC, LOGIN)
- `consumer_id` (UUID, FK → consumers, nullable)
- `status` (Enum: PENDING, PROCESSING, COMPLETED, FAILED, etc.)
- `priority` (Integer)
- `attempt` (Integer)
- `error` (String, nullable)
- `result` (JSONB, nullable)
- `created_at` (Timestamp)
- `completed_at` (Timestamp, nullable)

---

## Configuration

### Environment Variables

**Required:**
- `DATABASE_URL` - PostgreSQL connection string
- `SUPABASE_URL` - Supabase project URL
- `SUPABASE_KEY` - Supabase anon key
- `GMAIL_ACCOUNT` - Email for OTP reception
- `GMAIL_APP_PASSWORD` - Gmail app password

**Optional:**
- `DEFAULT_PASSWORD` - Default password for registrations
- `DEFAULT_MOBILE_NUMBER` - Default mobile for OTP
- `ENVIRONMENT` - dev/staging/production (determines storage backend)

---

## Testing

### Test Structure

```
tests/
├── unit/
│   ├── test_captcha.py
│   ├── test_otp.py
│   ├── test_config.py
│   ├── test_schemas.py
│   ├── test_consumer_service.py
│   ├── test_bill_service.py
│   └── test_job_service.py
└── integration/
    ├── test_storage.py
    └── test_database.py
```

### Current Status

- **46/46 tests passing**
- **0 regressions** from refactoring
- Coverage: Core services, schemas, automation utilities

---

## Deployment

### Requirements

- Python 3.11+
- PostgreSQL 14+
- Playwright (with Chromium)
- Tesseract OCR (for CAPTCHA)

### Docker Setup

```yaml
services:
  api:
    build: .
    ports:
      - "8000:8000"
    depends_on:
      - db

  worker:
    build: .
    command: python -m src.worker.main
    depends_on:
      - db

  db:
    image: postgres:14
    environment:
      POSTGRES_DB: msedcl
```

---

## Future Improvements

1. **Add Worker Pool**: Currently workers must be started manually
2. **Add Job Scheduler**: Automatically create sync jobs every 37 days
3. **Add Monitoring**: Prometheus metrics for job success/failure rates
4. **Add Dashboard**: Admin UI for viewing jobs and consumers
5. **Add Webhooks**: Notify clients when jobs complete
6. **Expand Templates**: Add strategies for Templates B, C, E, F
7. **Add Caching**: Redis for session caching
8. **Add Rate Limiting**: Prevent portal abuse

---

## API Migration Guide

### For Existing Clients

**Old (Deprecated):**
```http
POST /register
{
  "consumer_number": "123456789012"
}

Response: {
  "success": true,
  "consumer_id": "uuid",
  "message": "Registration successful"
}
```

**New (Recommended):**
```http
POST /jobs/registration
{
  "consumer_number": "123456789012"
}

Response: {
  "success": true,
  "job_id": "uuid",
  "consumer_id": "uuid"
}

GET /jobs/{job_id}

Response: {
  "job_id": "uuid",
  "status": "completed",
  "result": {...}
}
```

### Migration Steps

1. Update client to call `/jobs/registration` instead of `/register`
2. Store returned `job_id`
3. Poll `/jobs/{job_id}` for status
4. Handle `status: "completed"` or `status: "failed"`

---

## Support

For questions or issues:
1. Review this document for architectural decisions
2. Check `REFACTORING_PROGRESS.md` for phase-by-phase changes
3. Refer to inline code documentation (comprehensive docstrings)
4. Review commit messages for detailed change explanations

---

**Version History:**
- v2.0 (Dec 2025): Modular architecture refactoring complete
- v1.0 (Oct 2025): Initial monolithic implementation
