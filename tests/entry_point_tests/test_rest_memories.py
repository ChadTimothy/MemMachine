"""End-to-end tests for Memory endpoints (add, search, list, delete)."""

from uuid import uuid4

import pytest
import pytest_asyncio

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def memory_project(client):
    """Create a test project for memory tests."""
    org_id = f"test_org_{uuid4().hex[:8]}"
    project_id = f"test_project_{uuid4().hex[:8]}"

    response = await client.post(
        "/api/v2/projects",
        json={
            "org_id": org_id,
            "project_id": project_id,
            "description": "Test project for memory",
        },
    )
    assert response.status_code == 201

    yield org_id, project_id

    # Cleanup
    try:
        await client.post(
            "/api/v2/projects/delete",
            json={"org_id": org_id, "project_id": project_id},
        )
    except Exception:
        pass


@pytest.mark.asyncio
class TestMemoryOperations:
    """Test suite for memory operations."""

    async def test_add_memory(self, client, memory_project):
        """Test adding memory messages."""
        org_id, project_id = memory_project

        response = await client.post(
            "/api/v2/memories",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "messages": [{"role": "user", "content": "I like pizza"}],
                "session_id": f"session_{uuid4().hex[:8]}",
                "user_id": f"user_{uuid4().hex[:8]}",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert "results" in data
        assert len(data["results"]) == 1
        assert "uid" in data["results"][0]

    async def test_list_memories(self, client, memory_project):
        """Test listing memories."""
        org_id, project_id = memory_project
        session_id = f"session_{uuid4().hex[:8]}"
        user_id = f"user_{uuid4().hex[:8]}"

        await client.post(
            "/api/v2/memories",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "messages": [
                    {"role": "user", "content": "Message 1"},
                    {"role": "user", "content": "Message 2"},
                ],
                "session_id": session_id,
                "user_id": user_id,
            },
        )

        response = await client.post(
            "/api/v2/memories/list",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "session_id": session_id,
                "user_id": user_id,
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert "content" in data
        assert "episodic_memory" in data["content"]
        assert len(data["content"]["episodic_memory"]) == 2

    async def test_episode_count_increments(self, client, memory_project):
        """Test episode count increments."""
        org_id, project_id = memory_project

        count_response = await client.post(
            "/api/v2/projects/episode_count/get",
            json={"org_id": org_id, "project_id": project_id},
        )
        assert count_response.status_code == 200
        initial_count = count_response.json()["count"]

        await client.post(
            "/api/v2/memories",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "messages": [{"role": "user", "content": f"Message {i}"} for i in range(3)],
                "session_id": f"session_{uuid4().hex[:8]}",
                "user_id": f"user_{uuid4().hex[:8]}",
            },
        )

        count_response = await client.post(
            "/api/v2/projects/episode_count/get",
            json={"org_id": org_id, "project_id": project_id},
        )
        assert count_response.status_code == 200
        assert count_response.json()["count"] == initial_count + 3

    async def test_search_nonexistent_project(self, client):
        """Test searching nonexistent project."""
        org_id = f"nonexistent_{uuid4().hex[:8]}"
        project_id = f"nonexistent_{uuid4().hex[:8]}"

        response = await client.post(
            "/api/v2/memories/search",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "query": "test",
                "session_id": f"session_{uuid4().hex[:8]}",
                "user_id": f"user_{uuid4().hex[:8]}",
            },
        )

        assert response.status_code == 200
