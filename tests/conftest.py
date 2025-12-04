"""Pytest fixtures for MSEDCL tests."""

import pytest
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4
from datetime import datetime, date
from decimal import Decimal

# ============ Settings Fixtures ============


@pytest.fixture
def test_settings():
    """Test settings with safe defaults"""
    from src.core.config import Settings

    return Settings(
        DATABASE_URL="postgresql+asyncpg://test:test@localhost:5432/test",
        R2_ACCOUNT_ID="test",
        R2_ACCESS_KEY_ID="test",
        R2_SECRET_ACCESS_KEY="test",
        R2_BUCKET_NAME="test-bucket",
        GMAIL_USERNAME="test@test.com",
        GMAIL_APP_PASSWORD="test",
        ENVIRONMENT="development",  # Use valid enum value
        DEBUG=True,
    )


# ============ Database Fixtures ============


@pytest.fixture
async def db_session(test_settings):
    """
    Async database session for integration tests.
    Creates tables, yields session, rolls back after test.
    """
    from src.core.database import db
    from src.db.base import Base

    # Set test database URL
    import os

    original_url = os.environ.get("DATABASE_URL", "")
    original_env = os.environ.get("ENVIRONMENT", "")
    os.environ["DATABASE_URL"] = test_settings.DATABASE_URL
    os.environ["ENVIRONMENT"] = "development"

    try:
        # Initialize database
        await db.initialize()

        # Create tables (if not exists)
        async with db.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        # Create session
        async with db.get_session() as session:
            # Start transaction
            trans = await session.begin()

            try:
                yield session
            finally:
                # Rollback transaction
                await trans.rollback()
                await session.close()
    finally:
        # Cleanup
        await db.close()
        if original_url:
            os.environ["DATABASE_URL"] = original_url
        else:
            os.environ.pop("DATABASE_URL", None)
        if original_env:
            os.environ["ENVIRONMENT"] = original_env
        else:
            os.environ.pop("ENVIRONMENT", None)


@pytest.fixture
def mock_db_session():
    """Mock database session for unit tests"""
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    session.rollback = AsyncMock()
    session.add = MagicMock()
    session.delete = MagicMock()
    session.scalar = AsyncMock()
    session.scalars = AsyncMock()
    session.get = AsyncMock()
    session.begin = AsyncMock()
    session.close = AsyncMock()
    return session


# ============ Service Fixtures ============


@pytest.fixture
def mock_storage():
    """Mock storage client"""
    storage = AsyncMock()
    storage.upload = AsyncMock(return_value="path/to/file")
    storage.download = AsyncMock(return_value=b"pdf content")
    storage.get_presigned_url = AsyncMock(return_value="https://example.com/file")
    storage.health_check = AsyncMock(return_value=True)
    storage.bucket_name = "test-bucket"
    return storage


@pytest.fixture
def consumer_service(mock_db_session):
    """Consumer service with mocked dependencies"""
    from src.services.consumer import ConsumerService

    return ConsumerService(mock_db_session)


@pytest.fixture
def bill_service(mock_db_session):
    """Bill service with mocked dependencies"""
    from src.services.bill import BillService

    return BillService(mock_db_session)


@pytest.fixture
def job_service(mock_db_session):
    """Job service with mocked dependencies"""
    from src.services.job import JobService

    return JobService(mock_db_session)


# ============ Automation Fixtures ============


@pytest.fixture
def mock_page():
    """Mock Playwright page"""
    page = AsyncMock()
    page.goto = AsyncMock()
    page.click = AsyncMock()
    page.fill = AsyncMock()
    page.wait_for_selector = AsyncMock()
    page.screenshot = AsyncMock(return_value=b"screenshot")
    page.content = AsyncMock(return_value="<html></html>")
    page.query_selector = AsyncMock()
    page.query_selector_all = AsyncMock(return_value=[])
    page.evaluate = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    return page


@pytest.fixture
def mock_browser_context():
    """Mock Playwright browser context"""
    context = AsyncMock()
    context.new_page = AsyncMock()
    context.storage_state = AsyncMock(return_value={"cookies": []})
    context.close = AsyncMock()
    return context


@pytest.fixture
def captcha_solver(test_settings):
    """CAPTCHA solver (real for testing OCR)"""
    from src.automation.captcha import CaptchaSolver

    solver = CaptchaSolver(test_settings)
    return solver


# ============ Test Data Fixtures ============


@pytest.fixture
def sample_consumer():
    """Sample consumer data"""
    return {
        "id": uuid4(),
        "user_id": uuid4(),
        "consumer_number": "123456789012",
        "username": "msedcl_123456789012_abc123",
        "email": "msedcl_123456789012@example.com",
        "status": "active",
        "created_at": datetime.utcnow(),
    }


@pytest.fixture
def sample_consumer_model(sample_consumer):
    """Sample consumer model instance"""
    from src.models.consumer import Consumer

    consumer = Consumer()
    consumer.id = sample_consumer["id"]
    consumer.consumer_number = sample_consumer["consumer_number"]
    consumer.username = sample_consumer["username"]
    consumer.email = sample_consumer["email"]
    consumer.is_active = True
    consumer.created_at = sample_consumer["created_at"]
    return consumer


@pytest.fixture
def sample_job():
    """Sample job data"""
    return {
        "id": uuid4(),
        "type": "registration",
        "consumer_id": uuid4(),
        "status": "pending",
        "priority": 10,
        "attempt": 0,
        "created_at": datetime.utcnow(),
    }


@pytest.fixture
def sample_bill():
    """Sample bill data"""
    return {
        "id": uuid4(),
        "consumer_id": uuid4(),
        "bill_month": date(2024, 1, 1),
        "bill_number": "BILL123",
        "amount": Decimal("1234.56"),
        "due_date": date(2024, 1, 15),
        "download_url": "https://example.com/bill.pdf",
        "downloaded_at": datetime.utcnow(),
    }


@pytest.fixture
def sample_captcha_image():
    """Sample CAPTCHA image bytes"""
    import pathlib
    from PIL import Image
    import io

    fixture_path = pathlib.Path(__file__).parent / "fixtures" / "captcha_sample.png"
    if fixture_path.exists() and fixture_path.stat().st_size > 100:
        # Only use if it's a real file, not a placeholder
        return fixture_path.read_bytes()

    # Create a minimal valid PNG (50x20 white image) if fixture doesn't exist
    img = Image.new("RGB", (50, 20), color="white")
    img_bytes = io.BytesIO()
    img.save(img_bytes, format="PNG")
    return img_bytes.getvalue()


# ============ API Fixtures ============


@pytest.fixture
async def client(test_settings):
    """FastAPI test client"""
    from httpx import AsyncClient
    from src.main import create_app

    app = create_app()
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def auth_headers():
    """Mock auth headers for API tests"""
    user_id = str(uuid4())
    return {"Authorization": f"Bearer {user_id}"}
