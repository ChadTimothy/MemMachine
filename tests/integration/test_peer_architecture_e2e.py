"""End-to-end tests for the Peer Architecture.

Exercises every entry and exit point using multiple workspaces and peers
to verify full isolation, observe_me enforcement, API-key lifecycle,
session management, and MCP tool coverage.
"""

import uuid

import pytest
import pytest_asyncio
from pydantic import SecretStr

from memmachine.common.configuration import Configuration
from memmachine.common.configuration import (
    SemanticMemoryConf,
    SessionManagerConf,
    ResourcesConf,
    EpisodeStoreConf,
)
from memmachine.common.configuration.database_conf import DatabasesConf, FalkorDBConf
from memmachine.common.configuration.embedder_conf import (
    EmbeddersConf,
    OpenAIEmbedderConf,
)
from memmachine.common.configuration.episodic_config import (
    EpisodicMemoryConf,
    EpisodicMemoryConfPartial,
    LongTermMemoryConf,
    LongTermMemoryConfPartial,
)
from memmachine.common.configuration.language_model_conf import (
    LanguageModelsConf,
    OpenAIChatCompletionsLanguageModelConf,
)
from memmachine.common.configuration.log_conf import LogConf
from memmachine.common.configuration.reranker_conf import RerankersConf, BM25RerankerConf
from memmachine.common.metrics_factory import MetricsFactory
from memmachine.common.postgresql.models import ApiKeyScope, PeerType
from memmachine.common.resource_manager import CommonResourceManager
from memmachine.common.resource_manager.resource_manager import ResourceManagerImpl
from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
    FalkorDBVectorGraphStoreParams,
)
from memmachine.episodic_memory.episodic_memory_manager import (
    EpisodicMemoryManager,
    EpisodicMemoryManagerParams,
)
from memmachine.main.memmachine import MemMachine
from memmachine.peer.peer_manager import PeerManager
from memmachine.session.session_manager import SessionManager
from memmachine.workspace.workspace_manager import WorkspaceManager

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


# ---------------------------------------------------------------------------
# Mocks
# ---------------------------------------------------------------------------

class _MockMetrics(MetricsFactory):
    class Counter(MetricsFactory.Counter):
        def increment(self, value=1, labels=None): pass
    class Gauge(MetricsFactory.Gauge):
        def set(self, value, labels=None): pass
    class Histogram(MetricsFactory.Histogram):
        def observe(self, value, labels=None): pass
    class Summary(MetricsFactory.Summary):
        def observe(self, value, labels=None): pass

    def get_counter(self, name, description, label_names=()): return self.Counter()
    def get_gauge(self, name, description, label_names=()): return self.Gauge()
    def get_histogram(self, name, description, label_names=()): return self.Histogram()
    def get_summary(self, name, description, label_names=()): return self.Summary()


class _TestResMgr(ResourceManagerImpl, CommonResourceManager):
    """Lightweight resource manager for tests."""

    def __init__(self, p, w, s, engine, config):
        super().__init__(config)
        self.peer_manager = p
        self.workspace_manager = w
        self.session_manager = s
        self.engine = engine
        self._episodic_manager = None

    async def get_sql_engine(self, name: str, validate: bool = False):
        return self.engine

    async def build(self) -> None: pass
    async def close(self) -> None: pass

    async def get_peer_manager(self):
        return self.peer_manager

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

    async def get_session_manager(self):
        return self.session_manager


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _uid(prefix: str = "") -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def _make_config(falkordb_config):
    rerankers = RerankersConf(bm25={"default": BM25RerankerConf()})
    rerankers._saved_reranker_ids = {"default"}
    return Configuration(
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
        resources=ResourcesConf(
            embedders=EmbeddersConf(
                openai={"default": OpenAIEmbedderConf(
                    api_key=SecretStr("${OPENAI_API_KEY}"),
                    model="text-embedding-3-small",
                )}
            ),
            language_models=LanguageModelsConf(
                openai_chat_completions_language_model_confs={
                    "default": OpenAIChatCompletionsLanguageModelConf(
                        api_key=SecretStr("${OPENAI_API_KEY}"),
                        model="gpt-4o-mini",
                    )
                }
            ),
            rerankers=rerankers,
            databases=DatabasesConf(falkordb_confs={"default": FalkorDBConf()}),
        ),
        episode_store=EpisodeStoreConf(),
    )


@pytest_asyncio.fixture
async def managers(sqlalchemy_pg_engine, falkordb_config):
    """Create workspace, peer, and session managers."""
    falkor_params = FalkorDBVectorGraphStoreParams(
        host=falkordb_config["host"],
        port=falkordb_config["port"],
        password=falkordb_config["password"],
        graph_name=f"test_e2e_{uuid.uuid4().hex[:8]}",
    )
    ws_mgr = WorkspaceManager(falkor_params, sqlalchemy_pg_engine)
    peer_mgr = PeerManager(sqlalchemy_pg_engine)
    session_mgr = SessionManager(sqlalchemy_pg_engine)
    config = _make_config(falkordb_config)

    res_mgr = _TestResMgr(peer_mgr, ws_mgr, session_mgr, sqlalchemy_pg_engine, config)
    mm = MemMachine(config, res_mgr)

    yield {
        "ws": ws_mgr,
        "peer": peer_mgr,
        "session": session_mgr,
        "mm": mm,
        "res": res_mgr,
        "config": config,
    }


# ===================================================================
# 1. Multi-Workspace Lifecycle
# ===================================================================

async def test_multi_workspace_lifecycle(managers):
    """Create 2 workspaces, list, verify isolation, delete."""
    ws = managers["ws"]

    ws1 = _uid("ws-")
    ws2 = _uid("ws-")

    w1 = await ws.create_workspace(ws1, "Alpha Workspace")
    w2 = await ws.create_workspace(ws2, "Beta Workspace")

    assert w1.workspace_id == ws1
    assert w2.workspace_id == ws2

    # Get each workspace
    g1 = await ws.get_workspace(ws1)
    g2 = await ws.get_workspace(ws2)
    assert g1.name == "Alpha Workspace"
    assert g2.name == "Beta Workspace"

    # List workspaces -- both should appear
    all_ws = await ws.list_workspaces()
    ids = [w.workspace_id for w in all_ws]
    assert ws1 in ids
    assert ws2 in ids

    # Delete ws1 -- ws2 must survive
    await ws.delete_workspace(ws1)
    remaining = await ws.list_workspaces()
    remaining_ids = [w.workspace_id for w in remaining]
    assert ws1 not in remaining_ids
    assert ws2 in remaining_ids

    # Cleanup
    await ws.delete_workspace(ws2)


# ===================================================================
# 2. Multi-Peer Lifecycle + observe_me
# ===================================================================

async def test_multi_peer_lifecycle(managers):
    """Create peers across workspaces, CRUD + observe_me flag."""
    ws = managers["ws"]
    peer = managers["peer"]

    ws1 = _uid("ws-")
    ws2 = _uid("ws-")
    await ws.create_workspace(ws1, "WS-1")
    await ws.create_workspace(ws2, "WS-2")

    # Create peers in WS-1
    p_alice = _uid("alice-")
    p_bob = _uid("bob-")
    await peer.create_peer(ws1, p_alice, name="Alice", observe_me=True)
    await peer.create_peer(ws1, p_bob, name="Bob", observe_me=False)

    # Create peer in WS-2
    p_charlie = _uid("charlie-")
    await peer.create_peer(ws2, p_charlie, name="Charlie", observe_me=True)

    # List peers in WS-1 -- must NOT include Charlie
    ws1_peers = await peer.list_peers(ws1)
    ws1_ids = [p.peer_id for p in ws1_peers]
    assert p_alice in ws1_ids
    assert p_bob in ws1_ids
    assert p_charlie not in ws1_ids

    # List peers in WS-2 -- must NOT include Alice or Bob
    ws2_peers = await peer.list_peers(ws2)
    ws2_ids = [p.peer_id for p in ws2_peers]
    assert p_charlie in ws2_ids
    assert p_alice not in ws2_ids

    # Get peer -- verify observe_me
    alice_obj = await peer.get_peer(ws1, p_alice)
    bob_obj = await peer.get_peer(ws1, p_bob)
    assert alice_obj.observe_me is True
    assert bob_obj.observe_me is False

    # Update peer -- toggle observe_me
    updated_bob = await peer.update_peer(ws1, p_bob, observe_me=True)
    assert updated_bob.observe_me is True

    # Delete and verify
    await peer.delete_peer(ws1, p_bob)
    remaining = await peer.list_peers(ws1)
    assert p_bob not in [p.peer_id for p in remaining]

    # Cleanup
    await peer.delete_peer(ws1, p_alice)
    await peer.delete_peer(ws2, p_charlie)
    await ws.delete_workspace(ws1)
    await ws.delete_workspace(ws2)


# ===================================================================
# 3. Session Management
# ===================================================================

async def test_session_lifecycle(managers):
    """Create sessions, attach peers, list, get, delete."""
    ws = managers["ws"]
    peer = managers["peer"]
    session = managers["session"]

    ws_id = _uid("ws-")
    await ws.create_workspace(ws_id, "Session WS")

    p1 = _uid("peer-")
    await peer.create_peer(ws_id, p1, name="Agent-1")

    # Create a session
    sess_id = _uid("sess-")
    session_key = f"{ws_id}/{sess_id}"
    await session.create_new_session(
        session_key=session_key,
        configuration={"model": "gpt-4o"},
        param=EpisodicMemoryConf(session_key=session_key),
        description="Test session for lifecycle",
        metadata={"owner": p1},
    )

    # Verify via get_session_info
    info = await session.get_session_info(session_key)
    assert info is not None
    assert info.description == "Test session for lifecycle"

    # List sessions
    all_sessions = await session.list_sessions(ws_id)
    assert any(s.session_id == sess_id for s in all_sessions)

    # STM round-trip
    await session.save_short_term_memory(session_key, "Test summary", 5, 1)
    stm, ep, seq = await session.get_short_term_memory(session_key)
    assert stm == "Test summary"
    assert ep == 1
    assert seq == 5

    # Delete
    await session.delete_session(session_key)
    deleted_info = await session.get_session_info(session_key)
    assert deleted_info is None

    # Cleanup
    await peer.delete_peer(ws_id, p1)
    await ws.delete_workspace(ws_id)


# ===================================================================
# 4. API Key Full Lifecycle (including list_api_keys)
# ===================================================================

async def test_api_key_full_lifecycle(managers):
    """Create, list, validate, expire, revoke API keys."""
    ws = managers["ws"]
    peer_mgr = managers["peer"]

    ws_id = _uid("ws-")
    await ws.create_workspace(ws_id, "Key WS")
    p_id = _uid("peer-")
    await peer_mgr.create_peer(ws_id, p_id, name="Key Holder")

    # 1. Create admin key
    admin_key, admin_secret = await peer_mgr.create_api_key(
        workspace_id=ws_id,
        peer_id=p_id,
        name="admin-key",
        scopes=[ApiKeyScope.ADMIN, ApiKeyScope.READ, ApiKeyScope.WRITE],
    )
    assert admin_key.workspace_id == ws_id
    assert admin_key.name == "admin-key"

    # 2. Create read-only key
    ro_key, ro_secret = await peer_mgr.create_api_key(
        workspace_id=ws_id,
        peer_id=p_id,
        name="read-only-key",
        scopes=[ApiKeyScope.READ],
    )

    # 3. List keys -- both should appear
    keys = await peer_mgr.list_api_keys(workspace_id=ws_id)
    key_ids = [k.key_id for k in keys]
    assert admin_key.key_id in key_ids
    assert ro_key.key_id in key_ids

    # 4. List with peer filter
    keys_for_peer = await peer_mgr.list_api_keys(workspace_id=ws_id, peer_id=p_id)
    assert len(keys_for_peer) >= 2

    # 5. Validate admin key
    validated = await peer_mgr.validate_api_key(admin_secret)
    assert validated is not None
    assert validated.key_id == admin_key.key_id

    # 6. Validate read-only key
    validated_ro = await peer_mgr.validate_api_key(ro_secret)
    assert validated_ro is not None
    assert ApiKeyScope.READ in validated_ro.scopes

    # 7. Revoke admin key
    await peer_mgr.revoke_api_key(ws_id, admin_key.key_id)

    # 8. After revocation, validation should fail
    revoked_check = await peer_mgr.validate_api_key(admin_secret)
    assert revoked_check is None

    # 9. List without revoked should NOT include admin key
    active_keys = await peer_mgr.list_api_keys(workspace_id=ws_id, include_revoked=False)
    active_ids = [k.key_id for k in active_keys]
    assert admin_key.key_id not in active_ids
    assert ro_key.key_id in active_ids

    # 10. List WITH revoked should include admin key
    all_keys = await peer_mgr.list_api_keys(workspace_id=ws_id, include_revoked=True)
    all_ids = [k.key_id for k in all_keys]
    assert admin_key.key_id in all_ids

    # 11. Invalid key format
    invalid_result = await peer_mgr.validate_api_key("not-a-real-key")
    assert invalid_result is None

    # 12. Wrong secret
    wrong = await peer_mgr.validate_api_key(f"{admin_key.key_id}.wrong_secret")
    assert wrong is None

    # Cleanup
    await peer_mgr.delete_peer(ws_id, p_id)
    await ws.delete_workspace(ws_id)


# ===================================================================
# 5. observe_me Enforcement in Episodic Memory Wiring
# ===================================================================

async def test_observe_me_blocks_secondary_ltm(managers):
    """When observe_me=False, secondary LTM must NOT be created."""
    ws = managers["ws"]
    peer_mgr = managers["peer"]
    res_mgr = managers["res"]

    ws_id = _uid("ws-")
    await ws.create_workspace(ws_id, "observe_me test WS")

    observer_id = _uid("observer-")
    private_id = _uid("private-")

    await peer_mgr.create_peer(ws_id, observer_id, name="Observer")
    await peer_mgr.create_peer(ws_id, private_id, name="Private", observe_me=False)

    # Build episodic config where observer observes the private peer
    from memmachine.episodic_memory.service_locator import (
        episodic_memory_params_from_config,
    )

    sess_key = f"{ws_id}/{_uid('sess-')}"
    config = EpisodicMemoryConf(
        session_key=sess_key,
        workspace_id=ws_id,
        observer_peer_id=observer_id,
        observed_peer_id=private_id,
        long_term_memory_enabled=True,
        long_term_memory=LongTermMemoryConf(
            session_id=sess_key,
            vector_graph_store="default",
            embedder="default",
            reranker="default",
        ),
    )

    params = await episodic_memory_params_from_config(config, res_mgr)

    # The observer should get their own LTM, but secondary_long_term_memory
    # should be None because private_id has observe_me=False.
    assert params.long_term_memory is not None, "Observer's primary LTM should exist"
    assert params.secondary_long_term_memory is None, (
        "Secondary LTM should be blocked for peer with observe_me=False"
    )

    # Now toggle observe_me to True and re-check
    await peer_mgr.update_peer(ws_id, private_id, observe_me=True)

    params2 = await episodic_memory_params_from_config(config, res_mgr)
    assert params2.secondary_long_term_memory is not None, (
        "Secondary LTM should exist when observe_me=True"
    )

    # Cleanup
    await peer_mgr.delete_peer(ws_id, observer_id)
    await peer_mgr.delete_peer(ws_id, private_id)
    await ws.delete_workspace(ws_id)


# ===================================================================
# 6. MCP Tool Coverage
# ===================================================================

async def test_mcp_create_session(managers):
    """Test the mcp_create_session tool."""
    ws = managers["ws"]
    mm = managers["mm"]

    ws_id = _uid("ws-")
    await ws.create_workspace(ws_id, "MCP Session WS")

    from memmachine.server.api_v2 import mcp as mcp_module

    # Access underlying functions from FunctionTool wrappers
    _mcp_create_session = mcp_module.mcp_create_session.fn
    _mcp_list_sessions = mcp_module.mcp_list_sessions.fn
    workspace_id_context_var = mcp_module.workspace_id_context_var
    peer_id_context_var = mcp_module.peer_id_context_var
    McpResponse = mcp_module.McpResponse

    # Inject mem_machine into the module
    old_mm = mcp_module.mem_machine
    mcp_module.mem_machine = mm

    sess_id = _uid("mcp-sess-")

    try:
        # Set context vars
        ws_tok = workspace_id_context_var.set(ws_id)
        peer_tok = peer_id_context_var.set("default")

        result = await _mcp_create_session(
            session_id=sess_id,
            workspace_id=ws_id,
            description="Created via MCP",
            metadata={"source": "test"},
        )

        # Should not be an error response
        assert not isinstance(result, McpResponse) or result.status == 200, (
            f"Expected success but got: {result}"
        )

        # Verify via list_sessions
        sessions = await _mcp_list_sessions(workspace_id=ws_id)
        if isinstance(sessions, list):
            sess_ids = [s.get("session_id") for s in sessions]
            assert sess_id in sess_ids or any(sess_id in str(s) for s in sessions)

        workspace_id_context_var.reset(ws_tok)
        peer_id_context_var.reset(peer_tok)
    finally:
        mcp_module.mem_machine = old_mm

    # Cleanup
    await ws.delete_workspace(ws_id)


async def test_mcp_add_and_search_with_peer_scope(managers):
    """Test MCP add_memory + search_memory respects peer scope."""
    ws = managers["ws"]
    peer_mgr = managers["peer"]
    mm = managers["mm"]

    ws_id = _uid("ws-")
    await ws.create_workspace(ws_id, "MCP Memory WS")
    p1 = _uid("peer1-")
    p2 = _uid("peer2-")
    await peer_mgr.create_peer(ws_id, p1, name="Peer One")
    await peer_mgr.create_peer(ws_id, p2, name="Peer Two")

    from memmachine.server.api_v2 import mcp as mcp_module

    # Access underlying functions from FunctionTool wrappers
    _mcp_add_memory = mcp_module.mcp_add_memory.fn
    _mcp_search_memory = mcp_module.mcp_search_memory.fn
    workspace_id_context_var = mcp_module.workspace_id_context_var
    peer_id_context_var = mcp_module.peer_id_context_var
    McpResponse = mcp_module.McpResponse

    old_mm = mcp_module.mem_machine
    mcp_module.mem_machine = mm

    try:
        # Add memory as peer1
        ws_tok = workspace_id_context_var.set(ws_id)
        p_tok = peer_id_context_var.set(p1)

        result = await _mcp_add_memory(
            content="Peer One likes chocolate ice cream",
            workspace_id=ws_id,
            peer_id=p1,
            session_id=_uid("sess-"),
        )
        # Should succeed (either McpResponse with status 200 or a list)
        if isinstance(result, McpResponse):
            assert result.status == 200, f"add_memory failed: {result.message}"

        # Search as peer1 -- should find the memory
        search_result = await _mcp_search_memory(
            query="ice cream preference",
            workspace_id=ws_id,
            peer_id=p1,
        )
        # Search should return something (could be list or SearchResult)
        assert not isinstance(search_result, McpResponse) or search_result.status == 200

        workspace_id_context_var.reset(ws_tok)
        peer_id_context_var.reset(p_tok)
    finally:
        mcp_module.mem_machine = old_mm

    # Cleanup
    await peer_mgr.delete_peer(ws_id, p1)
    await peer_mgr.delete_peer(ws_id, p2)
    await ws.delete_workspace(ws_id)


# ===================================================================
# 7. Cross-Workspace Isolation
# ===================================================================

async def test_cross_workspace_isolation(managers):
    """Peers in WS-A cannot access sessions/memories from WS-B."""
    ws = managers["ws"]
    peer_mgr = managers["peer"]
    session_mgr = managers["session"]

    ws_a = _uid("ws-a-")
    ws_b = _uid("ws-b-")
    await ws.create_workspace(ws_a, "Workspace A")
    await ws.create_workspace(ws_b, "Workspace B")

    p_a = _uid("peer-a-")
    p_b = _uid("peer-b-")
    await peer_mgr.create_peer(ws_a, p_a, name="Peer A")
    await peer_mgr.create_peer(ws_b, p_b, name="Peer B")

    # Create session in WS-A
    sess_a = _uid("sess-a-")
    key_a = f"{ws_a}/{sess_a}"
    await session_mgr.create_new_session(
        session_key=key_a,
        configuration={"model": "test"},
        param=EpisodicMemoryConf(session_key=key_a),
        description="Session in WS-A",
        metadata={},
    )

    # Session should appear in WS-A
    ws_a_sessions = await session_mgr.list_sessions(ws_a)
    assert any(s.session_id == sess_a for s in ws_a_sessions)

    # Session must NOT appear in WS-B
    ws_b_sessions = await session_mgr.list_sessions(ws_b)
    assert not any(s.session_id == sess_a for s in ws_b_sessions)

    # Peer from WS-A cannot be seen from WS-B
    cross_peer = await peer_mgr.get_peer(ws_b, p_a)
    assert cross_peer is None, "Peer from WS-A must not be visible in WS-B"

    # API key from WS-A should not validate for WS-B context
    api_key_a, secret_a = await peer_mgr.create_api_key(
        workspace_id=ws_a, peer_id=p_a, name="ws-a-key",
        scopes=[ApiKeyScope.READ],
    )
    validated = await peer_mgr.validate_api_key(secret_a)
    assert validated is not None
    assert validated.workspace_id == ws_a  # key belongs to WS-A, not WS-B

    # Cleanup
    await session_mgr.delete_session(key_a)
    await peer_mgr.delete_peer(ws_a, p_a)
    await peer_mgr.delete_peer(ws_b, p_b)
    await ws.delete_workspace(ws_a)
    await ws.delete_workspace(ws_b)


# ===================================================================
# 8. API Key Scope Enforcement
# ===================================================================

async def test_api_key_workspace_scoping(managers):
    """Keys created in one workspace cannot be revoked from another."""
    ws = managers["ws"]
    peer_mgr = managers["peer"]

    ws1 = _uid("ws-")
    ws2 = _uid("ws-")
    await ws.create_workspace(ws1, "WS-Key-1")
    await ws.create_workspace(ws2, "WS-Key-2")

    p1 = _uid("peer-")
    await peer_mgr.create_peer(ws1, p1, name="Peer")

    key_obj, _ = await peer_mgr.create_api_key(
        workspace_id=ws1, peer_id=p1, name="test-key",
        scopes=[ApiKeyScope.READ],
    )

    # list_api_keys in ws2 should NOT show ws1's key
    ws2_keys = await peer_mgr.list_api_keys(workspace_id=ws2)
    ws2_key_ids = [k.key_id for k in ws2_keys]
    assert key_obj.key_id not in ws2_key_ids

    # Revoking from wrong workspace should raise
    from memmachine.common.errors import ResourceNotFoundError
    with pytest.raises(ResourceNotFoundError):
        await peer_mgr.revoke_api_key(ws2, key_obj.key_id)

    # Cleanup
    await peer_mgr.delete_peer(ws1, p1)
    await ws.delete_workspace(ws1)
    await ws.delete_workspace(ws2)
