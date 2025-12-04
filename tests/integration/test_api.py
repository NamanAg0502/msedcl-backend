"""Integration tests for API endpoints."""

import pytest
from httpx import AsyncClient
from uuid import uuid4


pytestmark = pytest.mark.integration


class TestHealthEndpoints:
    """Tests for health check endpoints"""

    async def test_liveness(self, client: AsyncClient):
        """Liveness probe returns 200"""
        response = await client.get("/health/live")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "live"

    async def test_readiness(self, client: AsyncClient):
        """Readiness probe returns 200"""
        response = await client.get("/health/ready")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ready"

    async def test_health_check_endpoint(self, client: AsyncClient):
        """Health check endpoint returns component status"""
        response = await client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "database" in data
        assert "storage" in data
        assert "timestamp" in data


class TestConsumerEndpoints:
    """Tests for consumer endpoints"""

    async def test_get_consumer_unauthorized(self, client: AsyncClient):
        """Request without auth returns 401"""
        response = await client.get("/api/v1/consumers/me")
        assert response.status_code == 401

    async def test_register_consumer_invalid_auth(self, client: AsyncClient):
        """Invalid auth header format returns 401"""
        response = await client.post(
            "/api/v1/consumers",
            json={"msedcl_consumer_id": "123456789012"},
            headers={"Authorization": "Invalid"},
        )
        assert response.status_code == 401

    async def test_register_consumer_missing_field(
        self, client: AsyncClient, auth_headers
    ):
        """Missing required field returns 422"""
        response = await client.post(
            "/api/v1/consumers",
            json={},
            headers=auth_headers,
        )
        assert response.status_code == 422

    async def test_register_consumer_invalid_consumer_id(
        self, client: AsyncClient, auth_headers
    ):
        """Invalid consumer ID format returns 422"""
        response = await client.post(
            "/api/v1/consumers",
            json={"msedcl_consumer_id": "123"},  # Too short
            headers=auth_headers,
        )
        assert response.status_code == 422


class TestRootEndpoint:
    """Tests for root endpoint"""

    async def test_root_endpoint(self, client: AsyncClient):
        """Root endpoint returns API info"""
        response = await client.get("/")
        assert response.status_code == 200
        data = response.json()
        assert "name" in data
        assert "version" in data
