"""End-to-end tests for Python SDK client against live HTTP server."""

import threading
import time
from uuid import uuid4

import pytest
import pytest_asyncio
import uvicorn

from memmachine.rest_client import MemMachineClient
from memmachine.server.app import MemMachineAPI

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


class TestSDKClient:
    """Test suite for Python SDK client."""

    async def test_create_client(self, server_url):
        """Test creating a MemMachineClient."""
        client = MemMachineClient(base_url=server_url)
        assert client is not None
        assert client.base_url == server_url
        client.close()

    async def test_create_project(self, server_url):
        """Test creating a project using SDK."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"

            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project",
            )

            assert project is not None
            assert project.org_id == org_id
            assert project.project_id == project_id
            assert project.description == "SDK test project"

            # Cleanup
            project.delete()
        finally:
            client.close()

    def test_get_project(self, server_url):
        """Test getting a project using SDK."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"

            # Create project first
            created_project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for get",
            )

            # Get the project
            fetched_project = client.get_project(
                org_id=org_id,
                project_id=project_id,
            )

            assert fetched_project is not None
            assert fetched_project.org_id == org_id
            assert fetched_project.project_id == project_id

            # Cleanup
            created_project.delete()
        finally:
            client.close()

    def test_add_messages_via_memory(self, server_url):
        """Test adding messages via Memory interface."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"
            user_id = f"user_{uuid4().hex[:8]}"

            # Create project
            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for memory operations",
            )

            # Create memory instance
            memory = project.memory(
                metadata={
                    "user_id": user_id,
                    "session_id": f"session_{uuid4().hex[:8]}",
                }
            )

            # Add messages (add returns list[AddMemoryResult])
            results = memory.add("I like pizza")
            assert results is not None
            assert len(results) > 0
            assert hasattr(results[0], "uid")

            # Cleanup
            project.delete()
        finally:
            client.close()

    def test_search_via_memory(self, server_url):
        """Test searching memories via Memory interface."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"
            user_id = f"user_{uuid4().hex[:8]}"

            # Create project
            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for search",
            )

            # Create memory instance
            memory = project.memory(
                metadata={
                    "user_id": user_id,
                    "session_id": f"session_{uuid4().hex[:8]}",
                }
            )

            # Add messages
            memory.add("I like pizza")
            memory.add("My favorite is pepperoni")

            # Search (returns SearchResult object)
            search_result = memory.search("What food do I like?")
            assert search_result is not None
            # SearchResult has episodes or results attribute
            episodes = getattr(search_result, "episodes", [])
            assert len(episodes) >= 1

            # Cleanup
            project.delete()
        finally:
            client.close()

    def test_list_memories_via_memory(self, server_url):
        """Test listing memories via Memory interface."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"
            user_id = f"user_{uuid4().hex[:8]}"

            # Create project
            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for list",
            )

            # Create memory instance
            memory = project.memory(
                metadata={
                    "user_id": user_id,
                    "session_id": f"session_{uuid4().hex[:8]}",
                }
            )

            # Add messages
            for i in range(3):
                memory.add(f"Message {i}")

            # List memories (returns ListResult object)
            list_result = memory.list()
            assert list_result is not None
            # ListResult has episodes attribute
            episodes = getattr(list_result, "episodes", [])
            assert len(episodes) == 3

            # Cleanup
            project.delete()
        finally:
            client.close()

    def test_list_projects(self, server_url):
        """Test listing projects via SDK."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"

            # Create project
            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for list",
            )

            # List projects (doesn't take org_id parameter)
            projects = client.list_projects()
            assert projects is not None
            assert len(projects) >= 1

            project_ids = [p.project_id for p in projects]
            assert project_id in project_ids

            # Cleanup
            project.delete()
        finally:
            client.close()

    def test_delete_project_via_sdk(self, server_url):
        """Test deleting a project via SDK."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"

            # Create project
            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for delete",
            )

            # Delete via project object
            result = project.delete()
            assert result is True

            # Verify project is deleted
            import requests

            with pytest.raises(requests.HTTPError):
                client.get_project(org_id=org_id, project_id=project_id)
        finally:
            client.close()

    def test_memory_with_different_roles(self, server_url):
        """Test adding messages with different roles."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"
            user_id = f"user_{uuid4().hex[:8]}"

            # Create project
            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for roles",
            )

            # Create memory instance
            memory = project.memory(
                metadata={
                    "user_id": user_id,
                    "session_id": f"session_{uuid4().hex[:8]}",
                }
            )

            # Add messages with different roles
            results1 = memory.add("User message", role="user")
            results2 = memory.add("Assistant message", role="assistant")
            results3 = memory.add("System message", role="system")

            assert len(results1) == 1
            assert len(results2) == 1
            assert len(results3) == 1

            # Verify by listing
            list_result = memory.list()
            episodes = getattr(list_result, "episodes", [])
            assert len(episodes) == 3

            # Cleanup
            project.delete()
        finally:
            client.close()

    def test_get_or_create_project(self, server_url):
        """Test get_or_create_project convenience method."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"

            # First call should create
            project1 = client.get_or_create_project(
                org_id=org_id,
                project_id=project_id,
                description="Test get_or_create",
            )
            assert project1 is not None

            # Second call should get existing
            project2 = client.get_or_create_project(
                org_id=org_id,
                project_id=project_id,
                description="Different description",  # Should be ignored for existing
            )
            assert project2 is not None
            assert project2.project_id == project1.project_id

            # Cleanup
            project1.delete()
        finally:
            client.close()

    def test_health_check(self, server_url):
        """Test health check endpoint."""
        client = MemMachineClient(base_url=server_url)

        try:
            health = client.health_check()
            assert health is not None
            assert "status" in health or "healthy" in str(health).lower()
        finally:
            client.close()

    def test_memory_search_with_limit(self, server_url):
        """Test searching memories with limit parameter."""
        client = MemMachineClient(base_url=server_url)

        try:
            org_id = f"sdk_test_org_{uuid4().hex[:8]}"
            project_id = f"sdk_test_project_{uuid4().hex[:8]}"
            user_id = f"user_{uuid4().hex[:8]}"

            # Create project
            project = client.create_project(
                org_id=org_id,
                project_id=project_id,
                description="SDK test project for search with limit",
            )

            # Create memory instance
            memory = project.memory(
                metadata={
                    "user_id": user_id,
                    "session_id": f"session_{uuid4().hex[:8]}",
                }
            )

            # Add multiple messages
            for i in range(5):
                memory.add(f"Test message {i}")

            # Search with limit
            search_result = memory.search("Test", limit=2)
            episodes = getattr(search_result, "episodes", [])
            assert len(episodes) <= 2

            # Cleanup
            project.delete()
        finally:
            client.close()
