"""End-to-end tests for Project CRUD endpoints."""

from uuid import uuid4

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


class TestProjectCRUD:
    """Test suite for project CRUD operations."""

    async def test_create_project(self, client):
        """Test creating a new project."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project for integration tests",
            },
        )

        if response.status_code != 201:
            print(f"DEBUG: Response status: {response.status_code}")
            print(f"DEBUG: Response body: {response.text}")
        assert response.status_code == 201
        data = response.json()
        assert data["org_id"] == org_id
        assert data["project_id"] == project_id
        assert "description" in data

    async def test_get_project(self, client):
        """Test retrieving a created project."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        # Create project first
        create_response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project for get test",
            },
        )
        assert create_response.status_code == 201

        # Get the project
        response = await client.post(
            "/api/v2/projects/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["org_id"] == org_id
        assert data["project_id"] == project_id
        assert data["description"] == "Test project for get test"

    async def test_list_projects(self, client):
        """Test listing projects."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        # Create project first
        create_response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project for list test",
            },
        )
        assert create_response.status_code == 201

        # List projects
        response = await client.post(
            "/api/v2/projects/list",
            json={
                "org_id": org_id,
            },
        )

        assert response.status_code == 200
        data = response.json()
        # Response is a list directly, not wrapped in {"projects": [...]}
        assert isinstance(data, list)
        projects = data
        assert len(projects) >= 1

        # Find our project in the list
        project_ids = [p["project_id"] for p in projects]
        assert project_id in project_ids

    async def test_get_episode_count_empty_project(self, client):
        """Test getting episode count for an empty project."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        # Create project first
        create_response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project for episode count",
            },
        )
        assert create_response.status_code == 201

        # Get episode count
        response = await client.post(
            "/api/v2/projects/episode_count/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 0

    async def test_delete_project(self, client):
        """Test deleting a project."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        # Create project first
        create_response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project for delete test",
            },
        )
        assert create_response.status_code == 201

        # Delete the project
        response = await client.post(
            "/api/v2/projects/delete",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )

        assert response.status_code == 204

        # Verify project is deleted
        get_response = await client.post(
            "/api/v2/projects/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )
        assert get_response.status_code == 404

    async def test_create_duplicate_project(self, client):
        """Test creating a duplicate project returns 409."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        # Create project first
        create_response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project",
            },
        )
        assert create_response.status_code == 201

        # Try to create duplicate
        duplicate_response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Duplicate project",
            },
        )

        assert duplicate_response.status_code == 409

    async def test_get_nonexistent_project(self, client):
        """Test getting a nonexistent project returns 404."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"nonexistent_{uuid4().hex[:8]}"

        response = await client.post(
            "/api/v2/projects/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )

        assert response.status_code == 404

    async def test_delete_nonexistent_project(self, client):
        """Test deleting a nonexistent project returns 404."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"nonexistent_{uuid4().hex[:8]}"

        response = await client.post(
            "/api/v2/projects/delete",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )

        assert response.status_code == 404

    async def test_create_project_with_metadata(self, client):
        """Test creating a project with metadata."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project with metadata",
                "metadata": {
                    "key1": "value1",
                    "key2": 42,
                },
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["org_id"] == org_id
        assert data["project_id"] == project_id
        # Metadata is stored at session level, not in config
        assert "config" in data
        assert "embedder" in data["config"]
        assert "reranker" in data["config"]

    async def test_create_project_empty_description(self, client):
        """Test creating a project with empty description."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        # Create project with empty description
        response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )

        assert response.status_code == 201
        data = response.json()
        assert data["org_id"] == org_id
        assert data["project_id"] == project_id
        # Default description should be empty string
        assert data["description"] == ""
