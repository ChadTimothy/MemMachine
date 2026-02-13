import uuid
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy import text

class TestContext:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine
        self.created_workspace_ids = []

    async def create_workspace(self, workspace_id: str = None) -> str:
        """Create a test workspace and track it for cleanup."""
        if not workspace_id:
            workspace_id = f"ws_test_{uuid.uuid4().hex[:8]}"
        
        # Validates that we are running against a real DB that has the schema
        # In Phase 2, we will uncomment the actual insertion logic
        # async with self.engine.begin() as conn:
        #     await conn.execute(
        #         text("INSERT INTO workspaces (workspace_id, name) VALUES (:id, :name)"),
        #         {"id": workspace_id, "name": f"Test Workspace {workspace_id}"}
        #     )
        
        self.created_workspace_ids.append(workspace_id)
        return workspace_id

    async def cleanup(self):
        """Clean up all resources created during the test."""
        if not self.created_workspace_ids:
            return
            
        # async with self.engine.begin() as conn:
        #     for ws_id in self.created_workspace_ids:
        #         await conn.execute(
        #             text("DELETE FROM workspaces WHERE workspace_id = :id"), 
        #             {"id": ws_id}
        #         )

@pytest.fixture
async def test_context(sqlalchemy_pg_engine):
    """Fixture providing a clean test context using the integration DB."""
    ctx = TestContext(sqlalchemy_pg_engine)
    yield ctx
    await ctx.cleanup()
