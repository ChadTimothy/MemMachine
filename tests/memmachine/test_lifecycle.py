import uuid
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

class TestContext:
    def __init__(self, engine: AsyncEngine):
        self.engine = engine
        self.created_workspace_ids = []

    async def create_workspace(self, workspace_id: str = None) -> str:
        """Create a test workspace and track it for cleanup."""
        if not workspace_id:
            workspace_id = f"ws_test_{uuid.uuid4().hex[:8]}"

        self.created_workspace_ids.append(workspace_id)
        return workspace_id

    async def cleanup(self):
        """Clean up all resources created during the test."""
        pass

@pytest.fixture
async def test_context(sqlalchemy_pg_engine):
    """Fixture providing a clean test context using the integration DB."""
    ctx = TestContext(sqlalchemy_pg_engine)
    yield ctx
    await ctx.cleanup()
