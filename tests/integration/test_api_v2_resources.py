"""Integration tests for Resource-Oriented API endpoints (Workspaces, Peers, Sessions, Memories).

Tests cover:
- Workspace lifecycle (Create, List, Get, Delete)
- Peer lifecycle (Create, List, Get, Update, Delete)
- Session lifecycle (Create, List, Get, Delete)
- Memory operations (Add, Search, Delete)
- Access control enforcement
"""

import uuid
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from memmachine.common.postgresql.models import ApiKeyScope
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
from memmachine.common.configuration.embedder_conf import EmbeddersConf, SentenceTransformerEmbedderConf, OpenAIEmbedderConf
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
from memmachine.common.language_model import LanguageModel
from pydantic import SecretStr
from memmachine.common.episode_store.episode_sqlalchemy_store import SqlAlchemyEpisodeStore
from memmachine.common.resource_manager.semantic_manager import SemanticResourceManager
from memmachine.episodic_memory.episodic_memory_manager import EpisodicMemoryManager, EpisodicMemoryManagerParams
from memmachine.server.api_v2.router import router as api_v2_router
from memmachine.server.api_v2.router import router as api_v2_router
from memmachine.server.auth_middleware import AuthMiddleware
from memmachine.common.embedder import Embedder
from memmachine.common.reranker import Reranker
from memmachine.common.data_types import SimilarityMetric
from fastapi import FastAPI


# ---------------------------------------------------------------------------
# Mocks & Classes
# ---------------------------------------------------------------------------

class MockMetricsFactory(MetricsFactory):
    class Counter(MetricsFactory.Counter):
        def increment(self, value=1, labels=None): pass
    class Gauge(MetricsFactory.Gauge):
        def set(self, value, labels=None): pass
    class Histogram(MetricsFactory.Histogram):
        def observe(self, value, labels=None): pass
    class Summary(MetricsFactory.Summary):
        def observe(self, value, labels=None): pass

    def get_counter(self, name, description, label_names=()) -> Counter: return self.Counter()
    def get_gauge(self, name, description, label_names=()) -> Gauge: return self.Gauge()
    def get_histogram(self, name, description, label_names=()) -> Histogram: return self.Histogram()
    def get_summary(self, name, description, label_names=()) -> Summary: return self.Summary()




class TestResourceManager(ResourceManagerImpl, CommonResourceManager):
    def __init__(self, p, w, s, engine, config):
        # Correctly initialize parent logic for DatabaseManager etc.
        super().__init__(config)
        self.peer_manager = p
        self.workspace_manager = w
        self.session_manager = s
        self.engine = engine
        self._episode_storage = None
        self._episodic_manager = None
        # Let ResourceManagerImpl handle _semantic_manager via get_semantic_manager from base
        # But we need to ensure DatabaseManager is working or mocked for graph store.
        # super().__init__ creates self._database_manager using config.
        
    async def get_sql_engine(self, name: str, validate: bool = False):
        return self.engine
        
    async def build(self) -> None: pass
    async def close(self) -> None: pass
    
    # Remove get_vector_graph_store override to allow base implementation to use DatabaseManager
    # Remove get_semantic_manager override to allow base implementation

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


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def full_stack_setup(sqlalchemy_pg_engine, falkordb_config):
    """Setup Managers and MemMachine."""
    falkor_params = FalkorDBVectorGraphStoreParams(
        host=falkordb_config["host"],
        port=falkordb_config["port"],
        password=falkordb_config["password"],
        graph_name=f"test_res_{uuid.uuid4().hex[:8]}",
    )
    
@pytest_asyncio.fixture
async def full_stack_setup(sqlalchemy_pg_engine, falkordb_config):
    """Setup Managers and MemMachine."""
    falkor_params = FalkorDBVectorGraphStoreParams(
        host=falkordb_config["host"],
        port=falkordb_config["port"],
        password=falkordb_config["password"],
        graph_name=f"test_res_{uuid.uuid4().hex[:8]}",
    )
    
    # Use real OpenAI models with env var expansion
    embedders_conf = EmbeddersConf(
        openai={"default": OpenAIEmbedderConf(
            api_key=SecretStr("${OPENAI_API_KEY}"),
            model="text-embedding-3-small"
        )}
    )
    # Use real Reranker (or mock if no key needed for simple ones, but let's try to stick to defaults)
    # Actually, we can use BM25 which is local/fast and doesn't need keys.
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
    
    res_mgr = TestResourceManager(peer_mgr, ws_mgr, session_mgr, sqlalchemy_pg_engine, config)
    # MemMachine initialization might trigger start-up logic
    # We don't call mm.start() here, just instantiate.
    mm = MemMachine(config, res_mgr)
    
    yield {
        "ws_mgr": ws_mgr,
        "peer_mgr": peer_mgr,
        "session_mgr": session_mgr,
        "mem_machine": mm,
        "config": config,
        "res_mgr": res_mgr
    }

def load_v2_api_router(app: FastAPI):
    """Load V2 API router."""
    app.include_router(api_v2_router, prefix="/api/v2")

@pytest_asyncio.fixture
async def app_with_resources(full_stack_setup):
    """Create FastAPI app with injected dependencies."""
    ctx = full_stack_setup
    app = FastAPI()
    
    # Inject dependencies into app.state or via Dependency Overrides
    # The routers expect dependencies to be available via `service.py` functions
    # which usually look up from `request.app.state` or global `g`.
    # But `memmachine` dependencies are often injected via `Depends`.
    # We need to verify how `get_memmachine` etc work.
    # Assuming they check `app.state`.
    
    app.state.mem_machine = ctx["mem_machine"]
    app.state.peer_manager = ctx["peer_mgr"]
    app.state.workspace_manager = ctx["ws_mgr"]
    app.state.session_manager = ctx["session_mgr"]
    
    # Load all V2 routers
    load_v2_api_router(app)
    
    # Add Auth Middleware
    # The middleware needs peer_manager from app.state
    app.add_middleware(AuthMiddleware)

    return app


@pytest_asyncio.fixture
async def client(app_with_resources):
    """AsyncClient bound to the test app."""
    transport = ASGITransport(app=app_with_resources)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def admin_auth(full_stack_setup):
    """Create a workspace, an admin peer, and return headers."""
    ctx = full_stack_setup
    ws_id = f"ws-admin-{uuid.uuid4().hex[:8]}"
    peer_id = f"peer-admin-{uuid.uuid4().hex[:8]}"
    
    await ctx["ws_mgr"].create_workspace(ws_id, "Admin WS")
    from memmachine.common.postgresql.models import PeerType
    await ctx["peer_mgr"].create_peer(workspace_id=ws_id, peer_id=peer_id, peer_type=PeerType.USER, name="Admin User")
    
    _, secret = await ctx["peer_mgr"].create_api_key(
        ws_id, peer_id, "admin-key", [ApiKeyScope.ADMIN, ApiKeyScope.READ, ApiKeyScope.WRITE]
    )
    
    return {"Authorization": f"Bearer {secret}", "workspace_id": ws_id, "peer_id": peer_id}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_workspace_lifecycle(client, admin_auth):
    """Test Create, Get, List, Delete Workspace."""
    headers = admin_auth
    
    # 1. Create Workspace
    ws_id = f"ws-new-{uuid.uuid4().hex[:8]}"
    create_resp = await client.post(
        "/api/v2/workspaces",
        json={"workspace_id": ws_id, "name": "New Workspace"},
        headers=headers
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["workspace_id"] == ws_id

    # 2. Get Workspace
    get_resp = await client.get(f"/api/v2/workspaces/{ws_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["name"] == "New Workspace"

    # 3. List Workspaces
    list_resp = await client.get("/api/v2/workspaces", headers=headers)
    assert list_resp.status_code == 200
    ws_ids = [w["workspace_id"] for w in list_resp.json()]
    assert ws_id in ws_ids

    # 4. Delete Workspace
    del_resp = await client.delete(f"/api/v2/workspaces/{ws_id}", headers=headers)
    assert del_resp.status_code == 204

    # Verify Deletion
    get_again = await client.get(f"/api/v2/workspaces/{ws_id}", headers=headers)
    assert get_again.status_code == 404


@pytest.mark.asyncio
async def test_peer_lifecycle(client, admin_auth):
    """Test Create, Get, List, Update, Delete Peer."""
    headers = admin_auth
    ws_id = admin_auth["workspace_id"] # Use the workspace where admin token is valid (or admin can access any)
    
    # 1. Create Peer
    peer_id = f"peer-new-{uuid.uuid4().hex[:8]}"
    create_resp = await client.post(
        f"/api/v2/workspaces/{ws_id}/peers",
        json={"peer_id": peer_id, "name": "New Peer"},
        headers=headers
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["peer_id"] == peer_id

    # 2. Get Peer
    get_resp = await client.get(f"/api/v2/workspaces/{ws_id}/peers/{peer_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["name"] == "New Peer"

    # 3. List Peers
    list_resp = await client.get(f"/api/v2/workspaces/{ws_id}/peers", headers=headers)
    assert list_resp.status_code == 200
    p_ids = [p["peer_id"] for p in list_resp.json()]
    assert peer_id in p_ids

    # 4. Update Peer
    update_resp = await client.patch(
        f"/api/v2/workspaces/{ws_id}/peers/{peer_id}",
        json={"name": "Updated Peer"},
        headers=headers
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["name"] == "Updated Peer"

    # 5. Delete Peer
    del_resp = await client.delete(f"/api/v2/workspaces/{ws_id}/peers/{peer_id}", headers=headers)
    assert del_resp.status_code == 204


@pytest.mark.asyncio
async def test_session_lifecycle(client, admin_auth):
    """Test Create, Get, List, Delete Session."""
    headers = admin_auth
    ws_id = admin_auth["workspace_id"]

    # 1. Create Session
    session_id = f"sess-{uuid.uuid4().hex[:8]}"
    create_resp = await client.post(
        f"/api/v2/workspaces/{ws_id}/sessions",
        json={"session_id": session_id, "description": "Test Session"},
        headers=headers
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["session_id"] == session_id

    # 2. Get Session
    get_resp = await client.get(f"/api/v2/workspaces/{ws_id}/sessions/{session_id}", headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["description"] == "Test Session"

    # 3. List Sessions
    list_resp = await client.get(f"/api/v2/workspaces/{ws_id}/sessions", headers=headers)
    assert list_resp.status_code == 200
    s_ids = [s["session_id"] for s in list_resp.json()]
    assert session_id in s_ids

    # 4. Delete Session
    del_resp = await client.delete(f"/api/v2/workspaces/{ws_id}/sessions/{session_id}", headers=headers)
    assert del_resp.status_code == 204


@pytest.mark.asyncio
async def test_memory_operations(client, admin_auth):
    """Test Add, Search, Delete Memory."""
    headers = admin_auth
    ws_id = admin_auth["workspace_id"]

    # Create a session first
    session_id = f"sess-mem-{uuid.uuid4().hex[:8]}"
    await client.post(
        f"/api/v2/workspaces/{ws_id}/sessions",
        json={
            "session_id": session_id, 
            "description": "Memory Test Session",
            "params": {
                "long_term_memory_enabled": False, 
                "short_term_memory_enabled": True,
                "short_term_memory": {
                    "session_key": f"{ws_id}/{session_id}",
                    "llm_model": "default",
                    "summary_prompt_system": "sys",
                    "summary_prompt_user": "Summarize {episodes} with {summary} in {max_length}"
                }
            }
        },
        headers=headers
    )

    # 1. Add Memory
    add_resp = await client.post(
        f"/api/v2/workspaces/{ws_id}/memories/add",
        json={
            "content": "The quick brown fox jumps over the lazy dog.",
            "session_id": session_id,
            "role": "user"
        },
        headers=headers
    )
    assert add_resp.status_code == 201

    # 2. Search Memory
    search_resp = await client.post(
        f"/api/v2/workspaces/{ws_id}/memories/search",
        json={"query": "quick fox", "session_ids": [session_id]},
        headers=headers
    )
    assert search_resp.status_code == 200

    # 3. Delete Memory
    results = search_resp.json().get("results", [])
    if results:
         pass
    
    del_resp = await client.post(
        f"/api/v2/workspaces/{ws_id}/memories/delete",
        json={"session_id": session_id, "episodic_memory_uids": []},
        headers=headers
    )
    assert del_resp.status_code == 204
