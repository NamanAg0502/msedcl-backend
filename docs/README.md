# MSEDCL Bill Automation System - Backend

A FastAPI-based backend system for automating MSEDCL (Maharashtra State Electricity Distribution Company Limited) bill retrieval, processing, and storage using browser automation and OCR.

## Features

- **Browser Automation**: Playwright-based automation for MSEDCL portal interaction
- **CAPTCHA Solving**: PaddleOCR integration for automated CAPTCHA recognition
- **PDF Storage**: Cloudflare R2 integration for scalable bill PDF storage
- **Async Database**: SQLAlchemy 2.0 with async PostgreSQL support
- **RESTful API**: FastAPI with comprehensive OpenAPI documentation
- **Database Migrations**: Alembic for version control and schema management
- **Structured Logging**: JSON-formatted logs for better observability
- **Error Handling**: Custom exceptions and retry mechanisms with exponential backoff

## Architecture

```
msedcl-automation/backend/
├── alembic/              # Database migrations
│   ├── versions/         # Migration scripts
│   ├── env.py
│   └── alembic.ini
├── src/
│   ├── api/
│   │   ├── routes/       # API endpoints
│   │   ├── deps.py       # Dependency injection
│   │   └── middleware.py # Custom middleware
│   ├── automation/
│   │   ├── browser.py    # Playwright browser management
│   │   └── ocr.py        # PaddleOCR service
│   ├── core/
│   │   ├── config.py     # Settings management
│   │   └── logging.py    # Logging configuration
│   ├── db/
│   │   └── base.py       # Database setup
│   ├── models/           # SQLAlchemy ORM models
│   ├── schemas/          # Pydantic request/response schemas
│   ├── services/         # Business logic services
│   ├── utils/            # Utilities and helpers
│   └── main.py           # FastAPI application
├── tests/                # Test suite
├── .env.example          # Environment variables template
├── requirements.txt      # Python dependencies
├── pyproject.toml        # Project configuration
└── main.py              # Application entry point
```

## Prerequisites

- Python 3.10+
- PostgreSQL 12+
- Cloudflare R2 account
- MSEDCL portal credentials

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/yourusername/msedcl-automation.git
cd msedcl-automation/backend
```

### 2. Create virtual environment

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
playwright install chromium
```

### 4. Configure environment

```bash
cp .env.example .env
# Edit .env with your configuration
```

### 5. Set up database

```bash
alembic upgrade head
```

## Configuration

All configuration is managed through environment variables. See `.env.example` for all available options.

Key configurations:

- **DATABASE_URL**: PostgreSQL connection string
- **R2_***: Cloudflare R2 credentials
- **PLAYWRIGHT_HEADLESS**: Browser headless mode
- **PADDLE_OCR_USE_GPU**: GPU acceleration for OCR

## Running the Application

### Development

```bash
python main.py
```

The API will be available at `http://localhost:8000` with documentation at `http://localhost:8000/api/docs`

### Production

```bash
gunicorn -w 4 -k uvicorn.workers.UvicornWorker src.main:app
```

## API Endpoints

### Health Check
- `GET /api/v1/health` - Basic health check
- `GET /api/v1/health/ready` - Readiness check

### Consumers
- `POST /api/v1/consumers` - Create consumer
- `GET /api/v1/consumers` - List consumers (paginated)
- `GET /api/v1/consumers/{id}` - Get consumer details
- `PATCH /api/v1/consumers/{id}` - Update consumer
- `DELETE /api/v1/consumers/{id}` - Delete consumer

### Bills
- `GET /api/v1/bills` - List bills (with filtering and pagination)
- `GET /api/v1/bills/{id}` - Get bill details
- `GET /api/v1/bills/consumer/{consumer_id}` - Get bills for consumer

## Database Schema

### Consumers Table
- `id` (UUID, PK)
- `consumer_number` (String, Unique)
- `name`, `phone`, `email`
- `username`, `password` (Encrypted)
- `is_active`, `login_failure_count`
- `created_at`, `updated_at`

### Bills Table
- `id` (UUID, PK)
- `consumer_id` (UUID, FK)
- `bill_number` (String, Unique)
- `bill_date`, `due_date`
- `energy_charges`, `fixed_charges`, `taxes`, `total_amount`
- `status` (pending/processed/failed/downloaded)
- `pdf_url`, `pdf_size`
- `created_at`, `updated_at`

### Task Logs Table
- `id` (UUID, PK)
- `consumer_id` (UUID, FK)
- `task_type`, `status`
- `start_time`, `end_time`, `duration_seconds`
- `error_message`, `error_type`, `retry_count`
- `result_data` (JSONB)

## Development

### Running Tests

```bash
pytest
pytest --cov=src  # With coverage
```

### Code Formatting

```bash
black src/ tests/
isort src/ tests/
```

### Type Checking

```bash
mypy src/
```

## Error Handling

The system includes custom exceptions for different failure scenarios:

- `BrowserAutomationException` - Browser automation failures
- `OCRException` - OCR processing failures
- `CAPTCHAException` - CAPTCHA solving failures
- `LoginException` - Authentication failures
- `BillDownloadException` - Bill download failures
- `StorageException` - Storage operation failures

## Logging

Logs are output in JSON format for better observability:

```json
{
  "timestamp": "2024-12-03T10:30:45.123456",
  "level": "INFO",
  "logger": "src.api.routes.consumers",
  "message": "Consumer created: CNR123456",
  "module": "consumers",
  "function": "create_consumer",
  "line": 35
}
```

## Monitoring and Debugging

- Enable request timing: Check `X-Process-Time` header in responses
- Database query logging: Set `DATABASE_ECHO=true` in development
- Verbose logging: Set `LOG_LEVEL=DEBUG`

## Security Considerations

- Encrypt consumer credentials in production
- Use strong `SECRET_KEY` for production
- Enable HTTPS in production
- Restrict CORS origins appropriately
- Implement rate limiting
- Use API key authentication for production deployments

## Troubleshooting

### Browser automation failures
- Ensure Chromium is installed: `playwright install chromium`
- Check system requirements for headless browser

### OCR accuracy issues
- Verify CAPTCHA image quality
- Tune OCR parameters in config
- Consider GPU acceleration for better performance

### Database connection issues
- Verify PostgreSQL is running
- Check DATABASE_URL format
- Ensure asyncpg is properly installed

## Future Enhancements

- [ ] Bill email notifications
- [ ] Scheduled automation jobs
- [ ] Advanced analytics dashboard
- [ ] Multi-language CAPTCHA support
- [ ] Machine learning-based CAPTCHA solving
- [ ] Webhook integrations
- [ ] GraphQL API support

## Contributing

Contributions are welcome! Please follow the development setup and ensure tests pass before submitting PRs.

## License

MIT License - see LICENSE file for details

## Support

For issues and feature requests, please open an issue on the GitHub repository.
