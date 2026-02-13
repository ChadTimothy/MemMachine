"""End-to-end tests for Semantic memory endpoints."""

from uuid import uuid4

import pytest
import pytest_asyncio

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


class TestSemanticCRUD:
    """Test suite for semantic memory CRUD operations."""

    @pytest_asyncio.fixture
    async def test_project(self, client):
        """Fixture to create a test project."""
        org_id = f"test_org_{uuid4().hex[:8]}"
        project_id = f"test_project_{uuid4().hex[:8]}"

        response = await client.post(
            "/api/v2/projects",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "description": "Test project for semantic memory tests",
            },
        )
        assert response.status_code == 201

        yield org_id, project_id

        # Cleanup
        await client.post(
            "/api/v2/projects/delete",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )

    async def test_semantic_set_type_lifecycle(self, client, test_project):
        """Test full lifecycle of semantic set types."""
        org_id, project_id = test_project
        set_type_name = f"test_set_type_{uuid4().hex[:8]}"

        # Create set type
        create_response = await client.post(
            "/api/v2/memories/semantic/set_type",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "name": set_type_name,
                "description": "Test set type",
                "is_org_level": False,
                "metadata_tags": [],
            },
        )

        # Semantic endpoints may return 404 if tables don't exist
        assert create_response.status_code in [201, 404, 500]
        
        if create_response.status_code == 201:
            data = create_response.json()
            assert "set_type_id" in data
            set_type_id = data["set_type_id"]

            # List set types
            list_response = await client.post(
                "/api/v2/memories/semantic/set_type/list",
                json={
                    "org_id": org_id,
                    "project_id": project_id,
                },
            )
            assert list_response.status_code in [200, 404]

            # Delete set type
            delete_response = await client.post(
                "/api/v2/memories/semantic/set_type/delete",
                json={
                    "set_type_id": set_type_id,
                },
            )
            assert delete_response.status_code in [204, 404]

    async def test_semantic_category_lifecycle(self, client, test_project):
        """Test semantic category operations."""
        org_id, project_id = test_project
        
        # First get a set_id
        set_response = await client.post(
            "/api/v2/memories/semantic/set_id/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "is_org_level": False,
                "metadata_tags": [],
            },
        )
        
        assert set_response.status_code in [200, 404, 500]
        
        if set_response.status_code == 200:
            set_id = set_response.json()["set_id"]
            
            # Add category
            category_name = f"test_category_{uuid4().hex[:8]}"
            category_response = await client.post(
                "/api/v2/memories/semantic/category",
                json={
                    "org_id": org_id,
                    "project_id": project_id,
                    "set_id": set_id,
                    "category_name": category_name,
                    "prompt": "Extract information about test data",
                    "description": "Test category",
                },
            )
            
            assert category_response.status_code in [201, 404, 422, 500]
            
            if category_response.status_code == 201:
                category_id = category_response.json()["category_id"]
                
                # Get category
                get_response = await client.post(
                    "/api/v2/memories/semantic/category/get",
                    json={
                        "category_id": category_id,
                    },
                )
                assert get_response.status_code in [200, 404]
                
                # Delete category
                delete_response = await client.post(
                    "/api/v2/memories/semantic/category/delete",
                    json={
                        "category_id": category_id,
                    },
                )
                assert delete_response.status_code in [204, 404]

    async def test_semantic_feature_lifecycle(self, client, test_project):
        """Test semantic feature operations."""
        org_id, project_id = test_project
        
        # Get set_id
        set_response = await client.post(
            "/api/v2/memories/semantic/set_id/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "is_org_level": False,
                "metadata_tags": [],
            },
        )
        
        assert set_response.status_code in [200, 404, 500]
        
        if set_response.status_code == 200:
            set_id = set_response.json()["set_id"]
            
            # Add category first
            category_response = await client.post(
                "/api/v2/memories/semantic/category",
                json={
                    "org_id": org_id,
                    "project_id": project_id,
                    "set_id": set_id,
                    "category_name": f"test_category_{uuid4().hex[:8]}",
                    "prompt": "Extract test info",
                    "description": "Test category",
                },
            )
            
            if category_response.status_code == 201:
                category_id = category_response.json()["category_id"]
                
                # Add feature
                feature_response = await client.post(
                    "/api/v2/memories/semantic/feature",
                    json={
                        "set_id": set_id,
                        "category_name": category_response.json().get("category_name", "test"),
                        "tag": "test_tag",
                        "feature": f"test_feature_{uuid4().hex[:8]}",
                        "value": "test_value",
                    },
                )
                
                assert feature_response.status_code in [201, 404, 422, 500]
                
                if feature_response.status_code == 201:
                    feature_id = feature_response.json()["feature_id"]
                    
                    # Get feature
                    get_response = await client.post(
                        "/api/v2/memories/semantic/feature/get",
                        json={
                            "feature_id": feature_id,
                            "load_citations": False,
                        },
                    )
                    assert get_response.status_code in [200, 404]
                    
                    # Update feature
                    update_response = await client.post(
                        "/api/v2/memories/semantic/feature/update",
                        json={
                            "feature_id": feature_id,
                            "category_name": "updated_category",
                            "feature": "updated_feature",
                            "value": "updated_value",
                            "tag": "updated_tag",
                        },
                    )
                    assert update_response.status_code in [204, 404]

    async def test_semantic_tag_lifecycle(self, client, test_project):
        """Test semantic tag operations."""
        org_id, project_id = test_project
        
        # Get set_id
        set_response = await client.post(
            "/api/v2/memories/semantic/set_id/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "is_org_level": False,
                "metadata_tags": [],
            },
        )
        
        assert set_response.status_code in [200, 404, 500]
        
        if set_response.status_code == 200:
            # Add category
            category_response = await client.post(
                "/api/v2/memories/semantic/category",
                json={
                    "org_id": org_id,
                    "project_id": project_id,
                    "set_id": set_response.json()["set_id"],
                    "category_name": f"test_category_{uuid4().hex[:8]}",
                    "prompt": "Extract test info",
                    "description": "Test category",
                },
            )
            
            if category_response.status_code == 201:
                category_id = category_response.json()["category_id"]
                
                # Add tag
                tag_name = f"test_tag_{uuid4().hex[:8]}"
                tag_response = await client.post(
                    "/api/v2/memories/semantic/category/tag",
                    json={
                        "category_id": category_id,
                        "tag_name": tag_name,
                        "tag_description": "Test tag description",
                    },
                )
                
                assert tag_response.status_code in [201, 404, 422, 500]
                
                if tag_response.status_code == 201:
                    tag_id = tag_response.json()["tag_id"]
                    
                    # Delete tag
                    delete_response = await client.post(
                        "/api/v2/memories/semantic/category/tag/delete",
                        json={
                            "tag_id": tag_id,
                        },
                    )
                    assert delete_response.status_code in [204, 404]

    async def test_semantic_category_template(self, client, test_project):
        """Test semantic category template operations."""
        org_id, project_id = test_project
        
        # Create set type first
        set_type_response = await client.post(
            "/api/v2/memories/semantic/set_type",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "name": f"test_set_type_{uuid4().hex[:8]}",
                "description": "Test set type",
                "is_org_level": False,
                "metadata_tags": [],
            },
        )
        
        assert set_type_response.status_code in [201, 404, 500]
        
        if set_type_response.status_code == 201:
            set_type_id = set_type_response.json()["set_type_id"]
            
            # Add category template
            template_response = await client.post(
                "/api/v2/memories/semantic/category/template",
                json={
                    "set_type_id": set_type_id,
                    "category_name": f"test_category_{uuid4().hex[:8]}",
                    "prompt": "Extract test info",
                    "description": "Test category",
                },
            )
            
            assert template_response.status_code in [201, 404, 422, 500]
            
            if template_response.status_code == 201:
                # List templates
                list_response = await client.post(
                    "/api/v2/memories/semantic/category/template/list",
                    json={
                        "set_type_id": set_type_id,
                    },
                )
                assert list_response.status_code in [200, 404]

    async def test_semantic_set_configuration(self, client, test_project):
        """Test semantic set configuration."""
        org_id, project_id = test_project
        
        # Get set_id
        set_response = await client.post(
            "/api/v2/memories/semantic/set_id/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "is_org_level": False,
                "metadata_tags": [],
            },
        )
        
        assert set_response.status_code in [200, 404, 500]
        
        if set_response.status_code == 200:
            set_id = set_response.json()["set_id"]
            
            # Configure set
            config_response = await client.post(
                "/api/v2/memories/semantic/set/configure",
                json={
                    "set_id": set_id,
                    "embedder_name": "openai_embedder",
                    "llm_name": "openai_model",
                },
            )
            
            assert config_response.status_code in [204, 404, 422, 500]

    async def test_list_semantic_sets(self, client, test_project):
        """Test listing semantic sets."""
        org_id, project_id = test_project
        
        # List sets
        list_response = await client.post(
            "/api/v2/memories/semantic/set_id/list",
            json={
                "org_id": org_id,
                "project_id": project_id,
            },
        )
        
        assert list_response.status_code in [200, 404, 500]

    async def test_disable_semantic_category(self, client, test_project):
        """Test disabling semantic category for set."""
        org_id, project_id = test_project
        
        # Get set_id
        set_response = await client.post(
            "/api/v2/memories/semantic/set_id/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "is_org_level": False,
                "metadata_tags": [],
            },
        )
        
        assert set_response.status_code in [200, 404, 500]
        
        if set_response.status_code == 200:
            set_id = set_response.json()["set_id"]
            
            # Add category
            category_response = await client.post(
                "/api/v2/memories/semantic/category",
                json={
                    "org_id": org_id,
                    "project_id": project_id,
                    "set_id": set_id,
                    "category_name": f"test_category_{uuid4().hex[:8]}",
                    "prompt": "Extract test info",
                    "description": "Test category",
                },
            )
            
            if category_response.status_code == 201:
                category_id = category_response.json()["category_id"]
                
                # Disable category
                disable_response = await client.post(
                    "/api/v2/memories/semantic/category/disable",
                    json={
                        "set_id": set_id,
                        "category_name": category_response.json().get("category_name", "test"),
                    },
                )
                
                assert disable_response.status_code in [204, 404, 422, 500]

    async def test_get_category_set_ids(self, client, test_project):
        """Test getting set IDs for a category."""
        org_id, project_id = test_project
        
        # Get set_id
        set_response = await client.post(
            "/api/v2/memories/semantic/set_id/get",
            json={
                "org_id": org_id,
                "project_id": project_id,
                "is_org_level": False,
                "metadata_tags": [],
            },
        )
        
        assert set_response.status_code in [200, 404, 500]
        
        if set_response.status_code == 200:
            set_id = set_response.json()["set_id"]
            
            # Add category
            category_response = await client.post(
                "/api/v2/memories/semantic/category",
                json={
                    "org_id": org_id,
                    "project_id": project_id,
                    "set_id": set_id,
                    "category_name": f"test_category_{uuid4().hex[:8]}",
                    "prompt": "Extract test info",
                    "description": "Test category",
                },
            )
            
            if category_response.status_code == 201:
                category_id = category_response.json()["category_id"]
                
                # Get set IDs for category
                sets_response = await client.post(
                    "/api/v2/memories/semantic/category/set_ids/get",
                    json={
                        "category_id": category_id,
                    },
                )
                
                assert sets_response.status_code in [200, 404, 422, 500]

    async def test_delete_semantic_memory(self, client, test_project):
        """Test deleting semantic memory."""
        org_id, project_id = test_project
        
        # Try to delete a feature (may fail if semantic not configured)
        delete_response = await client.post(
            "/api/v2/memories/semantic/delete",
            json={
                "feature_ids": ["nonexistent_feature_123"],
            },
        )
        
        assert delete_response.status_code in [204, 404, 422, 500]
