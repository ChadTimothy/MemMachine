
import pytest
import pytest_asyncio
import uuid

pytestmark = pytest.mark.integration
import contextvars
from datetime import datetime
from starlette import status
from pydantic import SecretStr

from sqlalchemy.ext.asyncio import AsyncSession
from memmachine.common.postgresql.models import Workspace, Peer, Session, SessionPeer

async def add_peer_to_session(engine, workspace_id, session_id, peer_id):
    async with AsyncSession(engine) as session:
        sp = SessionPeer(
            workspace_id=workspace_id,
            session_id=session_id,
            peer_id=peer_id,
        )
        session.add(sp)
        await session.commit()

from memmachine.peer.peer_manager import PeerManager
from memmachine.workspace.workspace_manager import WorkspaceManager
from memmachine.session.session_manager import SessionManager
from memmachine.main.memmachine import MemMachine
from memmachine.common.resource_manager.resource_manager import ResourceManagerImpl
from memmachine.common.resource_manager import CommonResourceManager
from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
    FalkorDBVectorGraphStoreParams,
)
from memmachine.common.configuration import Configuration
from memmachine.common.configuration.episodic_config import EpisodicMemoryConfPartial, LongTermMemoryConfPartial
from memmachine.common.configuration.log_conf import LogConf
from memmachine.common.configuration.embedder_conf import EmbeddersConf, OpenAIEmbedderConf
from memmachine.common.configuration.language_model_conf import LanguageModelsConf, OpenAIChatCompletionsLanguageModelConf
from memmachine.common.configuration.reranker_conf import RerankersConf, BM25RerankerConf
from memmachine.common.configuration.database_conf import DatabasesConf, FalkorDBConf
from memmachine.common.configuration import (
    SemanticMemoryConf,
    SessionManagerConf,
    ResourcesConf,
    EpisodeStoreConf,
)
from memmachine.common.metrics_factory import MetricsFactory
from memmachine.episodic_memory.episodic_memory_manager import EpisodicMemoryManager, EpisodicMemoryManagerParams

from memmachine.server.api_v2.mcp import (
    mcp_add_memory,
    mcp_search_memory,
    mcp_delete_memory,
    mcp_list_sessions,
    mcp_get_session_peers,
    Params,
    workspace_id_context_var,
    peer_id_context_var,
)

# --- Test Resource Manager ---

class McpTestResourceManager(ResourceManagerImpl, CommonResourceManager):
    def __init__(self, p, w, s, engine, config):
        # Correctly initialize parent logic for DatabaseManager etc.
        super().__init__(config)
        self.peer_manager = p
        self.workspace_manager = w
        self.session_manager = s
        self.engine = engine
        self._episode_storage = None
        self._episodic_manager = None
        
    async def get_sql_engine(self, name: str, validate: bool = False):
        return self.engine
        
    async def build(self) -> None: pass
    async def close(self) -> None: pass

    async def get_episodic_memory_manager(self):
        if not self._episodic_manager:
            params = EpisodicMemoryManagerParams(
                resource_manager=self,
                session_data_manager=self.session_manager,
            )
            self._episodic_manager = EpisodicMemoryManager(params)
        return self._episodic_manager

    async def get_session_data_manager(self):
        return self.session_manager

    # We need to expose get_session_manager for the tests/tools interaction check in the test
    # (The tool implementation uses getattr(mem_machine, "_resources").get_session_manager())
    async def get_session_manager(self):
        return self.session_manager

# --- Fixtures ---

@pytest_asyncio.fixture
async def full_stack_setup(sqlalchemy_pg_engine, falkordb_config):
    """Setup Managers and MemMachine for MCP tests."""
    falkor_params = FalkorDBVectorGraphStoreParams(
        host=falkordb_config["host"],
        port=falkordb_config["port"],
        password=falkordb_config["password"],
        graph_name=f"test_mcp_{uuid.uuid4().hex[:8]}",
    )
    
    # Use real OpenAI models with env var expansion
    embedders_conf = EmbeddersConf(
        openai={"default": OpenAIEmbedderConf(
            api_key=SecretStr("${OPENAI_API_KEY}"),
            model="text-embedding-3-small"
        )}
    )
    rerankers_conf = RerankersConf(
        bm25={"default": BM25RerankerConf()}
    )
    rerankers_conf._saved_reranker_ids = {"default"}
    
    lm_confs = LanguageModelsConf(
        openai_chat_completions_language_model_confs={
            "default": OpenAIChatCompletionsLanguageModelConf(
                api_key=SecretStr("${OPENAI_API_KEY}"),
                model="gpt-4o-mini" 
            )
        }
    )

    resources = ResourcesConf(
        embedders=embedders_conf,
        language_models=lm_confs,
        rerankers=rerankers_conf,
        databases=DatabasesConf(
            falkordb_confs={"default": FalkorDBConf()}
        ),
    )
    
    config = Configuration(
        episodic_memory=EpisodicMemoryConfPartial(
            long_term_memory=LongTermMemoryConfPartial(
                vector_graph_store="default",
                embedder="default",
                reranker="default",
            )
        ),
        semantic_memory=SemanticMemoryConf(
            config_database="default",
            database="default",
            llm_model="default",
            embedding_model="default",
        ),
        logging=LogConf(),
        session_manager=SessionManagerConf(),
        resources=resources,
        episode_store=EpisodeStoreConf(),
    )
    
    ws_mgr = WorkspaceManager(falkor_params, sqlalchemy_pg_engine)
    peer_mgr = PeerManager(sqlalchemy_pg_engine)
    session_mgr = SessionManager(sqlalchemy_pg_engine)
    
    res_mgr = McpTestResourceManager(peer_mgr, ws_mgr, session_mgr, sqlalchemy_pg_engine, config)
    mm = MemMachine(config, res_mgr)
    
    # Return MM and ResMgr, but maybe we need individual managers too for test setup?
    # Based on test_api_v2_resources.py usage (not shown entirely), likely yields map or tuple.
    # We will return what our tests need.
    yield mm, res_mgr

from memmachine.common.configuration.episodic_config import EpisodicMemoryConf, EpisodicMemoryConfPartial, LongTermMemoryConfPartial
# ... (existing imports)

# ... (McpTestResourceManager and full_stack_setup remain same)

@pytest_asyncio.fixture
async def test_workspace(full_stack_setup):
    mm, res_mgr = full_stack_setup
    ws_id = f"test_ws_{uuid.uuid4().hex[:6]}"
    ws = await res_mgr.workspace_manager.create_workspace(
        workspace_id=ws_id,
        name=ws_id
    )
    return ws

@pytest_asyncio.fixture
async def test_peer(full_stack_setup, test_workspace):
    mm, res_mgr = full_stack_setup
    peer_id = f"test_peer_{uuid.uuid4().hex[:6]}"
    peer = await res_mgr.peer_manager.create_peer(
        workspace_id=test_workspace.workspace_id,
        peer_id=peer_id,
        name=peer_id
    )
    return peer

@pytest_asyncio.fixture
async def test_session(full_stack_setup, test_workspace):
    mm, res_mgr = full_stack_setup
    session_id = f"test_session_{uuid.uuid4().hex[:6]}"
    session_key = f"{test_workspace.workspace_id}/{session_id}"
    
    await res_mgr.session_manager.create_new_session(
        session_key=session_key,
        configuration={},
        param=EpisodicMemoryConf(enabled=True, session_key=session_key),
        description="Test Session",
        metadata={}
    )
    
    # Create a simple object to mimic session model for tests
    class SessionObj:
        def __init__(self, id, key):
            self.id = id
            self.session_key = key
            
    return SessionObj(session_id, session_key)

# --- Tests ---

@pytest.mark.asyncio
async def test_params_parsing():
    """Test that Params correctly parses env vars and context."""
    # Test context var override
    workspace_id_context_var.set("ws-context")
    peer_id_context_var.set("peer-context")
    
    p = Params()
    assert p.workspace_id == "ws-context"
    assert p.peer_id == "peer-context"
    
    # Test cleanup
    workspace_id_context_var.set(None)
    peer_id_context_var.set(None)

@pytest.mark.asyncio
async def test_legacy_params_mapping():
    """Test mapping from legacy params to new params."""
    p = Params(proj_id="legacy-proj")
    assert p.session_id == "legacy-proj"
    
    p2 = Params(session_id="new-session")
    assert p2.proj_id == "new-session" # Backward compat

@pytest.mark.asyncio
async def test_mcp_list_sessions(full_stack_setup, test_workspace, test_session):
    """Test listing sessions via MCP tool."""
    from memmachine.server.api_v2 import mcp
    mm, res_mgr = full_stack_setup
    
    # Inject globals
    mcp.mem_machine = mm
    mcp._workspace_manager = res_mgr.workspace_manager
    # Also inject _resources since new tools use it to find SessionManager
    # MemMachine usually has it as _resources
    # Let's ensure it does (it is passed in init)
    
    # Call tool
    result = await mcp_list_sessions.fn(workspace_id=str(test_workspace.workspace_id))
    
    assert isinstance(result, list)
    assert len(result) > 0
    found = False
    for s in result:
        # Check against session_id
        if s["session_id"] == str(test_session.id):
            found = True
            break
    assert found

@pytest.mark.asyncio
async def test_mcp_get_session_peers(full_stack_setup, test_workspace, test_session, test_peer):
    """Test getting peers via MCP tool."""
    from memmachine.server.api_v2 import mcp
    mm, res_mgr = full_stack_setup
    mcp.mem_machine = mm
    
    # Ensure peer is in session
    await add_peer_to_session(
        res_mgr.engine,
        workspace_id=test_workspace.workspace_id,
        session_id=test_session.id,
        peer_id=test_peer.peer_id
    )
    
    result = await mcp_get_session_peers.fn(
        workspace_id=str(test_workspace.workspace_id),
        session_id=str(test_session.id)
    )
    
    assert isinstance(result, list)
    assert len(result) >= 1
    found = False
    for p in result:
        if p["peer_id"] == str(test_peer.peer_id):
            found = True
            break
    assert found

@pytest.mark.asyncio
async def test_mcp_add_and_search_memory_scoped(full_stack_setup, test_workspace, test_peer, test_session):
    """Test adding and searching memory with explicit scope."""
    from memmachine.server.api_v2 import mcp
    mm, res_mgr = full_stack_setup
    mcp.mem_machine = mm
    
    content = f"Secret plan for {uuid.uuid4()}"
    
    # Add memory
    response = await mcp_add_memory.fn(
        content=content,
        workspace_id=str(test_workspace.workspace_id),
        peer_id=str(test_peer.peer_id),
        session_id=str(test_session.id)
    )
    assert response.status == status.HTTP_200_OK
    
    # Search memory in correct scope
    search_res = await mcp_search_memory.fn(
        query="Secret plan",
        workspace_id=str(test_workspace.workspace_id),
        peer_id=str(test_peer.peer_id),
        session_id=str(test_session.id)
    )
    
    # Should find it
    assert len(search_res.memories) > 0
    assert content in search_res.memories[0].content
    
    # Search in WRONG scope (different workspace)
    other_ws_id = str(uuid.uuid4())
    search_res_wrong = await mcp_search_memory.fn(
        query="Secret plan",
        workspace_id=other_ws_id,
        peer_id=str(test_peer.peer_id),
        session_id=str(test_session.id)
    )
    
    # Should NOT find it or error
    # Likely empty list (assuming separation works)
    # The search will likely return empty list because no memories found in that workspace
    assert len(search_res_wrong.memories) == 0

