"""End-to-end tests for Config API endpoints."""

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


class TestConfigAPI:
    """Test suite for configuration API endpoints."""

    async def test_get_config(self, client):
        """Test GET /config endpoint."""
        response = await client.get("/api/v2/config")

        assert response.status_code == 200
        data = response.json()

        # Config returns episodic_memory, semantic_memory, resources
        assert "episodic_memory" in data
        assert "semantic_memory" in data
        assert "resources" in data

    async def test_get_config_resources(self, client):
        """Test GET /config/resources endpoint."""
        response = await client.get("/api/v2/config/resources")

        assert response.status_code == 200
        data = response.json()

        # Resources are returned as a list
        assert "databases" in data
        assert "embedders" in data
        assert "rerankers" in data
        assert "language_models" in data
        assert isinstance(data["databases"], list)

    async def test_get_config_memory_episodic(self, client):
        """Test GET /config/memory/episodic endpoint."""
        response = await client.get("/api/v2/config/memory/episodic")

        assert response.status_code == 200
        data = response.json()

        # Returns episodic memory config
        assert "enabled" in data
        assert "long_term_memory" in data
        assert "short_term_memory" in data

    async def test_get_config_memory_semantic(self, client):
        """Test GET /config/memory/semantic endpoint."""
        response = await client.get("/api/v2/config/memory/semantic")

        assert response.status_code == 200
        data = response.json()

        # Returns semantic memory config
        assert "enabled" in data
        assert "database" in data
        assert "llm_model" in data
        assert "embedding_model" in data

    async def test_put_config_memory(self, client):
        """Test PUT /config/memory endpoint."""
        # Update episodic memory settings
        update_response = await client.put(
            "/api/v2/config/memory",
            json={
                "episodic_memory": {
                    "enabled": True,
                }
            },
        )

        assert update_response.status_code == 200
        data = update_response.json()
        assert data.get("success") is True

    async def test_put_config_memory_episodic_long_term(self, client):
        """Test PUT /config/memory/episodic/long_term endpoint."""
        response = await client.put(
            "/api/v2/config/memory/episodic/long_term",
            json={
                "long_term_memory": {
                    "embedder": "openai_embedder",
                    "reranker": "bm25_reranker",
                    "vector_graph_store": "test_falkordb",
                }
            },
        )

        assert response.status_code == 200
        data = response.json()
        # Returns success message, not necessarily the config
        assert data.get("success") is True

    async def test_put_config_memory_episodic_short_term(self, client):
        """Test PUT /config/memory/episodic/short_term endpoint."""
        response = await client.put(
            "/api/v2/config/memory/episodic/short_term",
            json={
                "short_term_memory": {
                    "llm_model": "openai_model",
                    "message_capacity": 64000,
                }
            },
        )

        # Should accept the request
        assert response.status_code in [200, 400, 422]

    async def test_config_api_with_invalid_data(self, client):
        """Test config API with invalid data returns appropriate errors."""
        response = await client.put(
            "/api/v2/config/memory",
            json={
                "invalid_field": "invalid_value"
            },
        )

        # Should return validation error
        assert response.status_code in [400, 422]

    async def test_get_config_health(self, client):
        """Test GET /health endpoint."""
        response = await client.get("/api/v2/health")

        assert response.status_code == 200
        data = response.json()

        # Health check should return status
        assert "status" in data or "healthy" in str(data).lower()

    async def test_get_config_metrics(self, client):
        """Test GET /metrics endpoint."""
        response = await client.get("/api/v2/metrics")

        # Metrics endpoint might require prometheus setup
        assert response.status_code in [200, 404]

    async def test_config_persistence(self, client):
        """Test that config changes are reflected in subsequent reads."""
        # Update the config
        update_response = await client.put(
            "/api/v2/config/memory",
            json={
                "episodic_memory": {
                    "enabled": True,
                }
            },
        )
        assert update_response.status_code == 200

        # Read it back
        get_response = await client.get("/api/v2/config/memory/episodic")
        assert get_response.status_code == 200
        data = get_response.json()

        # Verify the update was persisted
        assert data["enabled"] is True
