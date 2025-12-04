# Quick Start Guide

## Setup (5 minutes)

### 1. Install dependencies
```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 2. Configure environment
```bash
cp .env.example .env
```

Edit `.env` and set at minimum:
```
DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/msedcl_db
SECRET_KEY=your-secret-key-here
```

### 3. Start PostgreSQL
Using Docker:
```bash
docker-compose up -d postgres
```

Or locally:
```bash
# Make sure PostgreSQL is running
psql -U postgres -h localhost
```

### 4. Run migrations
```bash
alembic upgrade head
```

### 5. Start the server
```bash
python main.py
```

API is now available at: **http://localhost:8000**
Docs: **http://localhost:8000/api/docs**

## Common Tasks

### Create a Consumer
```bash
curl -X POST "http://localhost:8000/api/v1/consumers" \
  -H "Content-Type: application/json" \
  -d '{
    "consumer_number": "CNR123456789",
    "name": "John Doe",
    "username": "user@msedcl.com",
    "password": "password123",
    "email": "john@example.com"
  }'
```

### List Consumers
```bash
curl "http://localhost:8000/api/v1/consumers"
```

### Get Health Status
```bash
curl "http://localhost:8000/api/v1/health"
```

### View API Documentation
Open in browser: http://localhost:8000/api/docs

## Using Docker

### Run everything with Docker Compose
```bash
docker-compose up
```

This starts:
- PostgreSQL database on port 5432
- FastAPI backend on port 8000

### Run individual services
```bash
# Only database
docker-compose up postgres

# Only backend
docker-compose up backend
```

## Troubleshooting

### "Connection refused" error
- Check if PostgreSQL is running
- Verify DATABASE_URL is correct
- Try: `psql -U user -h localhost -d msedcl_db`

### "ModuleNotFoundError"
```bash
# Reinstall dependencies
pip install -r requirements.txt --force-reinstall
```

### Playwright browser issues
```bash
# Reinstall browsers
playwright install chromium
```

### Database migration errors
```bash
# Rollback and retry
alembic downgrade base
alembic upgrade head
```

## Next Steps

1. **Set up Cloudflare R2**: Configure in `.env` for PDF storage
2. **Configure Supabase**: Optional alternative to local PostgreSQL
3. **Test browser automation**: Check `src/automation/browser.py`
4. **Test OCR**: Check `src/automation/ocr.py` with sample CAPTCHA
5. **Explore API routes**: Read `src/api/routes/` for endpoints
6. **Run tests**: `pytest tests/`

## Environment Variables Reference

```
# Core
APP_NAME                    Application name
DEBUG                       Enable debug mode
ENVIRONMENT                 development/staging/production
API_PORT                    API port (default: 8000)

# Database
DATABASE_URL               PostgreSQL connection string
DATABASE_ECHO              Log SQL queries

# Storage
R2_ACCOUNT_ID              Cloudflare R2 account
R2_ACCESS_KEY_ID           R2 access key
R2_SECRET_ACCESS_KEY       R2 secret
R2_BUCKET_NAME             S3 bucket name

# Automation
PLAYWRIGHT_HEADLESS        Browser headless mode
PLAYWRIGHT_TIMEOUT         Browser timeout (ms)

# Security
SECRET_KEY                 API secret key
```

## File Structure

```
backend/
├── src/
│   ├── api/               # FastAPI routes and dependencies
│   ├── models/            # Database models
│   ├── schemas/           # Pydantic schemas
│   ├── services/          # Business logic
│   ├── automation/        # Browser & OCR
│   ├── core/              # Config, logging
│   └── utils/             # Helpers, exceptions
├── alembic/               # Database migrations
├── tests/                 # Test suite
├── requirements.txt       # Dependencies
├── main.py               # Entry point
└── docker-compose.yml    # Docker setup
```

## API Endpoints

```
GET    /                           # Root
GET    /api/v1/health              # Health check
POST   /api/v1/consumers           # Create consumer
GET    /api/v1/consumers           # List consumers
GET    /api/v1/consumers/{id}      # Get consumer
PATCH  /api/v1/consumers/{id}      # Update consumer
DELETE /api/v1/consumers/{id}      # Delete consumer
GET    /api/v1/bills               # List bills
GET    /api/v1/bills/{id}          # Get bill
GET    /api/v1/bills/consumer/{id} # Get consumer bills
```

## Need Help?

- Check logs: Look for JSON logs with timestamps
- View API docs: http://localhost:8000/api/docs
- Read code: Start with `src/main.py`
- Run tests: `pytest -v tests/`

Happy automating! 🚀
