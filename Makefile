.PHONY: help dev worker scheduler test lint format docker-build docker-up docker-down docker-logs docker-dev docker-scheduler

help:
	@echo "Available commands:"
	@echo "  make dev      - Start development server"
	@echo "  make worker   - Start worker process"
	@echo "  make scheduler - Run scheduler script"
	@echo "  make test          - Run unit tests (excludes slow/integration/e2e)"
	@echo "  make test-all      - Run all tests"
	@echo "  make test-unit     - Run unit tests only"
	@echo "  make test-integration - Run integration tests only"
	@echo "  make test-e2e      - Run end-to-end tests only"
	@echo "  make test-cov      - Run tests with coverage report"
	@echo "  make test-watch    - Run tests in watch mode"
	@echo "  make lint     - Run linter"
	@echo "  make format   - Format code"
	@echo "  make docker-build      - Build Docker images"
	@echo "  make docker-up         - Start Docker services"
	@echo "  make docker-down       - Stop Docker services"
	@echo "  make docker-logs       - View Docker logs"
	@echo "  make docker-dev        - Start development Docker services"
	@echo "  make docker-scheduler  - Run scheduler container"

dev:
	python -m uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

worker:
	python -m src.worker.main

scheduler:
	python -m scripts.scheduler

test:
	pytest -m "not slow and not integration and not e2e"

test-all:
	pytest

test-unit:
	pytest -m unit

test-integration:
	pytest -m integration

test-e2e:
	pytest -m e2e

test-cov:
	pytest --cov=src --cov-report=html --cov-report=term-missing

test-watch:
	pytest-watch -- -m "not slow"

lint:
	ruff check .

format:
	ruff format .

docker-build:
	docker compose build

docker-up:
	docker compose up -d

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f

docker-dev:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up

docker-scheduler:
	docker compose run --rm scheduler
