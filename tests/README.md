# Test Suite for MSEDCL Automation System

This directory contains comprehensive tests for the MSEDCL automation system.

## Structure

```
tests/
├── __init__.py
├── conftest.py              # Shared pytest fixtures
├── fixtures/                # Test data files
│   ├── captcha_sample.png
│   ├── otp_email_sample.txt
│   └── README.md
├── unit/                    # Unit tests (no external dependencies)
│   ├── test_schemas.py
│   ├── test_consumer_service.py
│   ├── test_bill_service.py
│   ├── test_job_service.py
│   ├── test_captcha.py
│   ├── test_otp.py
│   └── test_config.py
├── integration/             # Integration tests (requires database)
│   ├── test_database.py
│   ├── test_storage.py
│   └── test_api.py
└── e2e/                     # End-to-end tests (requires all services)
    └── test_registration_flow.py
```

## Running Tests

### Unit Tests Only (Fast)

```bash
make test
# or
pytest -m "not slow and not integration and not e2e"
```

### All Unit Tests

```bash
make test-unit
# or
pytest -m unit
```

### Integration Tests

```bash
make test-integration
# or
pytest -m integration
```

### End-to-End Tests

```bash
make test-e2e
# or
pytest -m e2e
```

### With Coverage

```bash
make test-cov
# or
pytest --cov=src --cov-report=html --cov-report=term-missing
```

### Watch Mode

```bash
make test-watch
# or
pytest-watch -- -m "not slow"
```

## Test Markers

Tests are organized using pytest markers:

- `@pytest.mark.unit` - Unit tests (no external dependencies)
- `@pytest.mark.integration` - Integration tests (requires database)
- `@pytest.mark.e2e` - End-to-end tests (requires all services)
- `@pytest.mark.slow` - Slow tests (skipped by default)

## Fixtures

Common fixtures are defined in `conftest.py`:

- `test_settings` - Test configuration settings
- `mock_db_session` - Mocked database session
- `db_session` - Real database session for integration tests (with rollback)
- `mock_storage` - Mocked storage client
- `consumer_service`, `bill_service`, `job_service` - Service instances with mocked deps
- `sample_consumer`, `sample_job`, `sample_bill` - Sample test data
- `client` - FastAPI test client
- `auth_headers` - Mock authentication headers

## Coverage Goals

- Service layer: > 70% coverage
- Critical paths: > 80% coverage

## Notes

- Unit tests use mocks and should run quickly
- Integration tests require a test database
- E2E tests require all services to be running
- Slow tests are skipped by default (use `-m slow` to run them)
