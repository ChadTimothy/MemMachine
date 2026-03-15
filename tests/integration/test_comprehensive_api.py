"""Comprehensive integration tests for REST API and MCP endpoints.

Exercises every REST and MCP endpoint with multiple workspaces,
multiple peers per workspace, and verifies:
- CRUD on workspaces, peers, sessions, and API keys
- Authentication (missing/invalid/valid tokens)
- Scope enforcement (READ / WRITE / ADMIN)
- Cross-workspace data isolation
- MCP tool functions with workspace scoping

Prerequisites: PostgreSQL (with pgvector) and FalkorDB.
Configure via .env.test or environment variables.
"""

import uuid

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport

from memmachine.common.postgresql.models import ApiKeyScope, PeerType

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _h(token: str) -> dict[str, str]:
    """Build Authorization header."""
    return {"Authorization": f"Bearer {token}"}


def _uid() -> str:
    """Short unique suffix for test isolation."""
    return uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def managers(sqlalchemy_pg_engine, falkordb_config):
    """Instantiate workspace, peer, and session managers."""
    from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
        FalkorDBVectorGraphStoreParams,
    )
    from memmachine.peer.peer_manager import PeerManager
    from memmachine.session.session_manager import SessionManager
    from memmachine.workspace.workspace_manager import WorkspaceManager

    falkor = FalkorDBVectorGraphStoreParams(
        host=falkordb_config["host"],
        port=falkordb_config["port"],
        password=falkordb_config["password"],
        graph_name=f"test_api_{_uid()}",
    )
    yield {
        "ws": WorkspaceManager(falkor, sqlalchemy_pg_engine),
        "peer": PeerManager(sqlalchemy_pg_engine),
        "session": SessionManager(sqlalchemy_pg_engine),
        "engine": sqlalchemy_pg_engine,
    }


@pytest_asyncio.fixture
async def app(managers):
    """FastAPI test application with all routers and auth middleware."""
    from memmachine.server.api_v2.router import load_v2_api_router
    from memmachine.server.auth_middleware import AuthMiddleware

    _app = FastAPI()
    _app.state.peer_manager = managers["peer"]
    _app.state.workspace_manager = managers["ws"]
    _app.state.session_manager = managers["session"]
    load_v2_api_router(_app)
    _app.add_middleware(AuthMiddleware)
    yield _app


@pytest_asyncio.fixture
async def env(managers, app):
    """
    Two workspaces, three peers, five API keys, two sessions.

    Layout:
        Workspace A ("acme_<tag>")
            Peer "alice" (USER)  — READ+WRITE key
            Peer "bob"   (AGENT) — READ-only key
            Admin key — ADMIN+READ+WRITE (no peer)
            Session "chat-1"  (alice + bob joined)

        Workspace B ("globex_<tag>")
            Peer "charlie" (USER) — READ+WRITE key
            Admin key — ADMIN+READ+WRITE (no peer)
            Session "chat-1"  (charlie joined — same name, different data)
    """
    ws_mgr = managers["ws"]
    pm = managers["peer"]
    sm = managers["session"]
    tag = _uid()

    ws_a = f"acme_{tag}"
    ws_b = f"globex_{tag}"

    # --- Workspaces ---
    await ws_mgr.create_workspace(ws_a, name="Acme Corp")
    await ws_mgr.create_workspace(ws_b, name="Globex Inc")

    # --- Peers ---
    await pm.create_peer(ws_a, "alice", PeerType.USER, name="Alice")
    await pm.create_peer(ws_a, "bob", PeerType.AGENT, name="Bob")
    await pm.create_peer(ws_b, "charlie", PeerType.USER, name="Charlie")

    # --- API keys ---
    _, tk_admin_a = await pm.create_api_key(
        ws_a, scopes=[ApiKeyScope.ADMIN, ApiKeyScope.READ, ApiKeyScope.WRITE]
    )
    _, tk_alice = await pm.create_api_key(
        ws_a, peer_id="alice", scopes=[ApiKeyScope.READ, ApiKeyScope.WRITE]
    )
    _, tk_bob = await pm.create_api_key(
        ws_a, peer_id="bob", scopes=[ApiKeyScope.READ]
    )
    _, tk_admin_b = await pm.create_api_key(
        ws_b, scopes=[ApiKeyScope.ADMIN, ApiKeyScope.READ, ApiKeyScope.WRITE]
    )
    _, tk_charlie = await pm.create_api_key(
        ws_b, peer_id="charlie", scopes=[ApiKeyScope.READ, ApiKeyScope.WRITE]
    )

    # --- Sessions ---
    from memmachine.common.configuration.episodic_config import EpisodicMemoryConf

    await sm.create_new_session(
        session_key=f"{ws_a}/chat-1",
        configuration={},
        param=EpisodicMemoryConf(session_key=f"{ws_a}/chat-1"),
        description="Acme team chat",
        metadata={},
    )
    await sm.create_new_session(
        session_key=f"{ws_b}/chat-1",
        configuration={},
        param=EpisodicMemoryConf(session_key=f"{ws_b}/chat-1"),
        description="Globex team chat",
        metadata={},
    )

    # --- Link peers to sessions ---
    from memmachine.common.postgresql.models import SessionPeer
    from sqlalchemy.ext.asyncio import AsyncSession as SA

    async with SA(managers["engine"]) as s:
        s.add(SessionPeer(workspace_id=ws_a, session_id="chat-1", peer_id="alice"))
        s.add(SessionPeer(workspace_id=ws_a, session_id="chat-1", peer_id="bob"))
        s.add(SessionPeer(workspace_id=ws_b, session_id="chat-1", peer_id="charlie"))
        await s.commit()

    yield {
        "ws_a": ws_a,
        "ws_b": ws_b,
        "tokens": {
            "admin_a": tk_admin_a,
            "alice": tk_alice,
            "bob": tk_bob,
            "admin_b": tk_admin_b,
            "charlie": tk_charlie,
        },
        "managers": managers,
    }


@pytest_asyncio.fixture
async def client(app, env):
    """httpx AsyncClient bound to the test FastAPI app."""
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as c:
        yield c, env


# ===========================================================================
# 1. AUTHENTICATION BASICS
# ===========================================================================


class TestAuth:
    """Verify token validation at the middleware level."""

    @pytest.mark.asyncio
    async def test_no_token_returns_401(self, client):
        c, _ = client
        r = await c.get("/api/v2/workspaces")
        assert r.status_code == 401

    @pytest.mark.asyncio
    async def test_malformed_token_returns_401(self, client):
        c, _ = client
        r = await c.get("/api/v2/workspaces", headers={"Authorization": "Bearer noperiod"})
        assert r.status_code == 401

    @pytest.mark.asyncio
    async def test_invalid_token_returns_401(self, client):
        c, _ = client
        r = await c.get("/api/v2/workspaces", headers=_h("bad_id.bad_secret"))
        assert r.status_code == 401

    @pytest.mark.asyncio
    async def test_valid_admin_token_succeeds(self, client):
        c, env = client
        r = await c.get("/api/v2/workspaces", headers=_h(env["tokens"]["admin_a"]))
        assert r.status_code == 200

    @pytest.mark.asyncio
    async def test_health_is_public(self, client):
        c, _ = client
        r = await c.get("/api/v2/health")
        assert r.status_code == 200
        assert r.json()["status"] == "healthy"

    @pytest.mark.asyncio
    async def test_revoked_key_returns_401(self, client):
        c, env = client
        pm = env["managers"]["peer"]
        ws = env["ws_a"]

        # Create a key, then revoke it
        _, token = await pm.create_api_key(ws, scopes=[ApiKeyScope.READ])
        key_id = token.split(".")[0]
        await pm.revoke_api_key(ws, key_id)

        r = await c.get(
            f"/api/v2/workspaces/{ws}/peers",
            headers=_h(token),
        )
        assert r.status_code == 401


# ===========================================================================
# 2. WORKSPACE CRUD
# ===========================================================================


class TestWorkspaces:
    @pytest.mark.asyncio
    async def test_list_workspaces_admin(self, client):
        c, env = client
        r = await c.get("/api/v2/workspaces", headers=_h(env["tokens"]["admin_a"]))
        assert r.status_code == 200
        ws_ids = [w["workspace_id"] for w in r.json()]
        assert env["ws_a"] in ws_ids

    @pytest.mark.asyncio
    async def test_list_workspaces_non_admin_forbidden(self, client):
        c, env = client
        r = await c.get("/api/v2/workspaces", headers=_h(env["tokens"]["alice"]))
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_get_own_workspace(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 200
        assert r.json()["workspace_id"] == env["ws_a"]
        assert r.json()["name"] == "Acme Corp"

    @pytest.mark.asyncio
    async def test_get_other_workspace_forbidden(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_create_workspace_admin(self, client):
        c, env = client
        new_id = f"new_ws_{_uid()}"
        r = await c.post(
            "/api/v2/workspaces",
            headers=_h(env["tokens"]["admin_a"]),
            json={"workspace_id": new_id, "name": "New Workspace"},
        )
        assert r.status_code == 201
        assert r.json()["workspace_id"] == new_id

    @pytest.mark.asyncio
    async def test_create_workspace_non_admin_forbidden(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/workspaces",
            headers=_h(env["tokens"]["alice"]),
            json={"workspace_id": f"fail_{_uid()}", "name": "Fail"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_create_duplicate_workspace_409(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/workspaces",
            headers=_h(env["tokens"]["admin_a"]),
            json={"workspace_id": env["ws_a"], "name": "Duplicate"},
        )
        assert r.status_code == 409

    @pytest.mark.asyncio
    async def test_delete_workspace_admin(self, client):
        c, env = client
        del_id = f"del_ws_{_uid()}"
        await c.post(
            "/api/v2/workspaces",
            headers=_h(env["tokens"]["admin_a"]),
            json={"workspace_id": del_id, "name": "Temp"},
        )
        r = await c.delete(
            f"/api/v2/workspaces/{del_id}",
            headers=_h(env["tokens"]["admin_a"]),
        )
        assert r.status_code == 204

    @pytest.mark.asyncio
    async def test_delete_nonexistent_workspace_404(self, client):
        c, env = client
        r = await c.delete(
            "/api/v2/workspaces/does_not_exist",
            headers=_h(env["tokens"]["admin_a"]),
        )
        assert r.status_code == 404


# ===========================================================================
# 3. PEER CRUD
# ===========================================================================


class TestPeers:
    @pytest.mark.asyncio
    async def test_list_peers_in_own_workspace(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/peers",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 200
        peer_ids = [p["peer_id"] for p in r.json()]
        assert "alice" in peer_ids
        assert "bob" in peer_ids
        assert "charlie" not in peer_ids

    @pytest.mark.asyncio
    async def test_list_peers_cross_workspace_forbidden(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}/peers",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_get_peer(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/peers/alice",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Alice"
        assert r.json()["type"] == "user"

    @pytest.mark.asyncio
    async def test_get_nonexistent_peer_404(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/peers/nobody",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 404

    @pytest.mark.asyncio
    async def test_create_peer_write_scope(self, client):
        c, env = client
        pid = f"dave_{_uid()}"
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/peers",
            headers=_h(env["tokens"]["alice"]),
            json={"peer_id": pid, "name": "Dave", "type": "agent"},
        )
        assert r.status_code == 201
        assert r.json()["peer_id"] == pid

    @pytest.mark.asyncio
    async def test_create_peer_read_only_forbidden(self, client):
        c, env = client
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/peers",
            headers=_h(env["tokens"]["bob"]),
            json={"peer_id": f"fail_{_uid()}", "name": "Fail"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_update_peer(self, client):
        c, env = client
        r = await c.patch(
            f"/api/v2/workspaces/{env['ws_a']}/peers/bob",
            headers=_h(env["tokens"]["alice"]),
            json={"name": "Bob Updated"},
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Bob Updated"

    @pytest.mark.asyncio
    async def test_delete_peer(self, client):
        c, env = client
        pid = f"temp_{_uid()}"
        await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/peers",
            headers=_h(env["tokens"]["alice"]),
            json={"peer_id": pid, "name": "Temp"},
        )
        r = await c.delete(
            f"/api/v2/workspaces/{env['ws_a']}/peers/{pid}",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 204

    @pytest.mark.asyncio
    async def test_filter_peers_by_type(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/peers?type=agent",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 200
        for p in r.json():
            assert p["type"] == "agent"


# ===========================================================================
# 4. SESSION CRUD
# ===========================================================================


class TestSessions:
    @pytest.mark.asyncio
    async def test_list_sessions(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 200
        sids = [s["session_id"] for s in r.json()]
        assert "chat-1" in sids

    @pytest.mark.asyncio
    async def test_list_sessions_cross_workspace_forbidden(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}/sessions",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_get_session(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/chat-1",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 200
        assert r.json()["session_id"] == "chat-1"
        assert r.json()["description"] == "Acme team chat"

    @pytest.mark.asyncio
    async def test_get_nonexistent_session_404(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/no_such",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 404

    @pytest.mark.asyncio
    async def test_create_session_write_scope(self, client):
        c, env = client
        sid = f"s_{_uid()}"
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["alice"]),
            json={"session_id": sid, "description": "Test session"},
        )
        assert r.status_code == 201
        assert r.json()["session_id"] == sid

    @pytest.mark.asyncio
    async def test_create_session_read_only_forbidden(self, client):
        c, env = client
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["bob"]),
            json={"session_id": f"fail_{_uid()}", "description": "Nope"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_same_session_name_different_workspaces(self, client):
        """Both workspaces have 'chat-1' but with different data."""
        c, env = client
        r_a = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/chat-1",
            headers=_h(env["tokens"]["alice"]),
        )
        r_b = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}/sessions/chat-1",
            headers=_h(env["tokens"]["charlie"]),
        )
        assert r_a.status_code == 200
        assert r_b.status_code == 200
        assert r_a.json()["description"] == "Acme team chat"
        assert r_b.json()["description"] == "Globex team chat"

    @pytest.mark.asyncio
    async def test_delete_session(self, client):
        c, env = client
        sid = f"del_{_uid()}"
        await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["alice"]),
            json={"session_id": sid, "description": "Temp"},
        )
        r = await c.delete(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/{sid}",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 204

    @pytest.mark.asyncio
    async def test_delete_session_read_only_forbidden(self, client):
        c, env = client
        r = await c.delete(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/chat-1",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_create_duplicate_session_409(self, client):
        c, env = client
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["alice"]),
            json={"session_id": "chat-1", "description": "Duplicate"},
        )
        assert r.status_code == 409


# ===========================================================================
# 5. API KEY MANAGEMENT
# ===========================================================================


class TestApiKeys:
    @pytest.mark.asyncio
    async def test_create_api_key_admin(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys",
            headers=_h(env["tokens"]["admin_a"]),
            json={
                "workspace_id": env["ws_a"],
                "peer_id": "alice",
                "scopes": ["read"],
            },
        )
        assert r.status_code == 201
        data = r.json()
        assert data["workspace_id"] == env["ws_a"]
        assert data["peer_id"] == "alice"
        assert "secret" in data

    @pytest.mark.asyncio
    async def test_create_api_key_non_admin_forbidden(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys",
            headers=_h(env["tokens"]["alice"]),
            json={"workspace_id": env["ws_a"], "scopes": ["read"]},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_list_api_keys(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/auth/keys?workspace_id={env['ws_a']}",
            headers=_h(env["tokens"]["admin_a"]),
        )
        assert r.status_code == 200
        assert len(r.json()) >= 3  # admin + alice + bob keys at minimum

    @pytest.mark.asyncio
    async def test_list_api_keys_non_admin_forbidden(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/auth/keys?workspace_id={env['ws_a']}",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_validate_valid_key(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys/validate",
            headers=_h(env["tokens"]["admin_a"]),
            json={"key": env["tokens"]["alice"]},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["valid"] is True
        assert data["workspace_id"] == env["ws_a"]
        assert data["peer_id"] == "alice"

    @pytest.mark.asyncio
    async def test_validate_invalid_key(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys/validate",
            headers=_h(env["tokens"]["admin_a"]),
            json={"key": "bogus.secretvalue123456"},
        )
        assert r.status_code == 200
        assert r.json()["valid"] is False

    @pytest.mark.asyncio
    async def test_revoke_and_verify(self, client):
        c, env = client
        pm = env["managers"]["peer"]
        ws = env["ws_a"]

        # Create a fresh key
        create_r = await c.post(
            "/api/v2/auth/keys",
            headers=_h(env["tokens"]["admin_a"]),
            json={"workspace_id": ws, "scopes": ["read"]},
        )
        key_id = create_r.json()["key_id"]
        secret = create_r.json()["secret"]

        # Verify it works
        r1 = await c.get(
            f"/api/v2/workspaces/{ws}/peers",
            headers=_h(secret),
        )
        assert r1.status_code == 200

        # Revoke it
        r2 = await c.post(
            "/api/v2/auth/keys/revoke",
            headers=_h(env["tokens"]["admin_a"]),
            json={"key_id": key_id, "workspace_id": ws},
        )
        assert r2.status_code == 204

        # Verify it no longer works
        r3 = await c.get(
            f"/api/v2/workspaces/{ws}/peers",
            headers=_h(secret),
        )
        assert r3.status_code == 401

    @pytest.mark.asyncio
    async def test_revoke_nonexistent_key_404(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys/revoke",
            headers=_h(env["tokens"]["admin_a"]),
            json={"key_id": "nonexistent", "workspace_id": env["ws_a"]},
        )
        assert r.status_code == 404

    @pytest.mark.asyncio
    async def test_create_key_with_expiry(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys",
            headers=_h(env["tokens"]["admin_a"]),
            json={
                "workspace_id": env["ws_a"],
                "scopes": ["read"],
                "expires_in_days": 30,
            },
        )
        assert r.status_code == 201


# ===========================================================================
# 6. SCOPE ENFORCEMENT
# ===========================================================================


class TestScopeEnforcement:
    """Bob has READ-only access to workspace A.
    Alice has READ+WRITE but not ADMIN."""

    @pytest.mark.asyncio
    async def test_read_can_list_peers(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/peers",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r.status_code == 200

    @pytest.mark.asyncio
    async def test_read_can_get_peer(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/peers/alice",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r.status_code == 200

    @pytest.mark.asyncio
    async def test_read_cannot_create_peer(self, client):
        c, env = client
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/peers",
            headers=_h(env["tokens"]["bob"]),
            json={"peer_id": f"nope_{_uid()}", "name": "Nope"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_read_cannot_update_peer(self, client):
        c, env = client
        r = await c.patch(
            f"/api/v2/workspaces/{env['ws_a']}/peers/alice",
            headers=_h(env["tokens"]["bob"]),
            json={"name": "Hacked"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_read_cannot_delete_peer(self, client):
        c, env = client
        r = await c.delete(
            f"/api/v2/workspaces/{env['ws_a']}/peers/alice",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_read_can_list_sessions(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r.status_code == 200

    @pytest.mark.asyncio
    async def test_read_cannot_create_session(self, client):
        c, env = client
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["bob"]),
            json={"session_id": f"nope_{_uid()}", "description": "Nope"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_read_cannot_delete_session(self, client):
        c, env = client
        r = await c.delete(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/chat-1",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_write_cannot_manage_api_keys(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys",
            headers=_h(env["tokens"]["alice"]),
            json={"workspace_id": env["ws_a"], "scopes": ["read"]},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_write_cannot_list_api_keys(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/auth/keys?workspace_id={env['ws_a']}",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_write_cannot_revoke_api_keys(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/auth/keys/revoke",
            headers=_h(env["tokens"]["alice"]),
            json={"key_id": "anything", "workspace_id": env["ws_a"]},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_write_cannot_create_workspace(self, client):
        c, env = client
        r = await c.post(
            "/api/v2/workspaces",
            headers=_h(env["tokens"]["alice"]),
            json={"workspace_id": f"nope_{_uid()}", "name": "Nope"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_write_cannot_delete_workspace(self, client):
        c, env = client
        r = await c.delete(
            f"/api/v2/workspaces/{env['ws_a']}",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403


# ===========================================================================
# 7. CROSS-WORKSPACE ISOLATION
# ===========================================================================


class TestCrossWorkspaceIsolation:
    """Peers with non-admin scopes cannot cross workspace boundaries."""

    @pytest.mark.asyncio
    async def test_alice_cannot_list_globex_peers(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}/peers",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_alice_cannot_get_charlie(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}/peers/charlie",
            headers=_h(env["tokens"]["alice"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_charlie_cannot_list_acme_sessions(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["charlie"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_charlie_cannot_get_acme_workspace(self, client):
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}",
            headers=_h(env["tokens"]["charlie"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_alice_cannot_create_peer_in_globex(self, client):
        c, env = client
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_b']}/peers",
            headers=_h(env["tokens"]["alice"]),
            json={"peer_id": f"spy_{_uid()}", "name": "Spy"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_alice_cannot_create_session_in_globex(self, client):
        c, env = client
        r = await c.post(
            f"/api/v2/workspaces/{env['ws_b']}/sessions",
            headers=_h(env["tokens"]["alice"]),
            json={"session_id": f"spy_{_uid()}", "description": "Spy session"},
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_charlie_cannot_delete_acme_session(self, client):
        c, env = client
        r = await c.delete(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/chat-1",
            headers=_h(env["tokens"]["charlie"]),
        )
        assert r.status_code == 403

    @pytest.mark.asyncio
    async def test_admin_a_has_global_access(self, client):
        """Admin scope grants global access (by design)."""
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}/peers",
            headers=_h(env["tokens"]["admin_a"]),
        )
        # ADMIN scope bypasses workspace check — this is by design
        assert r.status_code == 200

    @pytest.mark.asyncio
    async def test_ws_b_peers_visible_only_to_ws_b(self, client):
        """Verify workspace B data is independent."""
        c, env = client
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_b']}/peers",
            headers=_h(env["tokens"]["charlie"]),
        )
        assert r.status_code == 200
        peer_ids = [p["peer_id"] for p in r.json()]
        assert "charlie" in peer_ids
        assert "alice" not in peer_ids
        assert "bob" not in peer_ids


# ===========================================================================
# 8. MCP TOOL TESTS
# ===========================================================================


class TestMCPTools:
    """Test MCP tool functions directly (not via HTTP).

    These tests inject globals into the mcp module and call tool
    functions via their .fn() methods.
    """

    @pytest_asyncio.fixture
    async def mcp_env(self, env):
        """Set up MCP module globals for direct tool testing."""
        from memmachine.server.api_v2 import mcp as mcp_module
        from memmachine.common.configuration import (
            Configuration,
            EpisodeStoreConf,
            ResourcesConf,
            SemanticMemoryConf,
            SessionManagerConf,
        )
        from memmachine.common.configuration.database_conf import DatabasesConf
        from memmachine.common.configuration.embedder_conf import EmbeddersConf
        from memmachine.common.configuration.episodic_config import EpisodicMemoryConfPartial
        from memmachine.common.configuration.language_model_conf import LanguageModelsConf
        from memmachine.common.configuration.log_conf import LogConf
        from memmachine.common.configuration.reranker_conf import RerankersConf
        from memmachine.common.resource_manager import CommonResourceManager
        from memmachine.common.resource_manager.resource_manager import ResourceManagerImpl
        from memmachine.main.memmachine import MemMachine

        mgrs = env["managers"]

        config = Configuration(
            episodic_memory=EpisodicMemoryConfPartial(),
            semantic_memory=SemanticMemoryConf(
                enabled=False, config_database="", database=""
            ),
            logging=LogConf(),
            session_manager=SessionManagerConf(),
            resources=ResourcesConf(
                embedders=EmbeddersConf(),
                language_models=LanguageModelsConf(),
                rerankers=RerankersConf(),
                databases=DatabasesConf(),
            ),
            episode_store=EpisodeStoreConf(),
        )

        class _MinimalResourceManager(ResourceManagerImpl, CommonResourceManager):
            def __init__(self, pm, ws, sm, engine, cfg):
                super().__init__(cfg)
                self.peer_manager = pm
                self.workspace_manager = ws
                self.session_manager = sm
                self.engine = engine

            async def get_sql_engine(self, name="default", validate=False):
                return self.engine

            async def build(self):
                pass

            async def close(self):
                pass

            async def get_session_data_manager(self):
                return self.session_manager

            async def get_session_manager(self):
                return self.session_manager

        res_mgr = _MinimalResourceManager(
            mgrs["peer"], mgrs["ws"], mgrs["session"], mgrs["engine"], config
        )
        mm = MemMachine(config, res_mgr)

        orig_mm = mcp_module.mem_machine
        orig_pm = mcp_module._peer_manager
        orig_wm = mcp_module._workspace_manager

        mcp_module.mem_machine = mm
        mcp_module._peer_manager = mgrs["peer"]
        mcp_module._workspace_manager = mgrs["ws"]

        yield env

        mcp_module.mem_machine = orig_mm
        mcp_module._peer_manager = orig_pm
        mcp_module._workspace_manager = orig_wm

    # --- list_sessions ---

    @pytest.mark.asyncio
    async def test_mcp_list_sessions_ws_a(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_list_sessions

        result = await mcp_list_sessions.fn(workspace_id=mcp_env["ws_a"])
        assert isinstance(result, list)
        assert any(s["session_id"] == "chat-1" for s in result)

    @pytest.mark.asyncio
    async def test_mcp_list_sessions_ws_b(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_list_sessions

        result = await mcp_list_sessions.fn(workspace_id=mcp_env["ws_b"])
        assert isinstance(result, list)
        assert any(s["session_id"] == "chat-1" for s in result)
        # Verify the session data is workspace-specific
        for s in result:
            if s["session_id"] == "chat-1":
                assert "Globex" in s["description"]

    @pytest.mark.asyncio
    async def test_mcp_list_sessions_nonexistent_workspace_empty(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_list_sessions

        result = await mcp_list_sessions.fn(workspace_id="nonexistent_ws")
        assert isinstance(result, list)
        assert len(result) == 0

    # --- get_session_peers ---

    @pytest.mark.asyncio
    async def test_mcp_get_session_peers_ws_a(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_get_session_peers

        result = await mcp_get_session_peers.fn(
            workspace_id=mcp_env["ws_a"],
            session_id="chat-1",
        )
        assert isinstance(result, list)
        peer_ids = [p["peer_id"] for p in result]
        assert "alice" in peer_ids
        assert "bob" in peer_ids
        assert "charlie" not in peer_ids  # charlie is in ws_b

    @pytest.mark.asyncio
    async def test_mcp_get_session_peers_ws_b(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_get_session_peers

        result = await mcp_get_session_peers.fn(
            workspace_id=mcp_env["ws_b"],
            session_id="chat-1",
        )
        peer_ids = [p["peer_id"] for p in result]
        assert "charlie" in peer_ids
        assert "alice" not in peer_ids
        assert "bob" not in peer_ids

    @pytest.mark.asyncio
    async def test_mcp_get_session_peers_returns_join_time(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_get_session_peers

        result = await mcp_get_session_peers.fn(
            workspace_id=mcp_env["ws_a"],
            session_id="chat-1",
        )
        for p in result:
            assert "peer_id" in p
            assert "session_id" in p
            assert "joined_at" in p

    # --- create_session ---

    @pytest.mark.asyncio
    async def test_mcp_create_session(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_create_session

        sid = f"mcp_s_{_uid()}"
        result = await mcp_create_session.fn(
            session_id=sid,
            workspace_id=mcp_env["ws_a"],
            description="Created via MCP",
        )
        assert isinstance(result, dict)
        assert result["session_id"] == sid
        assert result["status"] == "created"

    @pytest.mark.asyncio
    async def test_mcp_create_session_appears_in_list(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_create_session, mcp_list_sessions

        sid = f"mcp_vis_{_uid()}"
        await mcp_create_session.fn(
            session_id=sid,
            workspace_id=mcp_env["ws_a"],
            description="Visibility test",
        )
        result = await mcp_list_sessions.fn(workspace_id=mcp_env["ws_a"])
        assert any(s["session_id"] == sid for s in result)

    @pytest.mark.asyncio
    async def test_mcp_create_session_not_visible_in_other_workspace(self, mcp_env):
        from memmachine.server.api_v2.mcp import mcp_create_session, mcp_list_sessions

        sid = f"mcp_iso_{_uid()}"
        await mcp_create_session.fn(
            session_id=sid,
            workspace_id=mcp_env["ws_a"],
            description="Isolation test",
        )
        result_b = await mcp_list_sessions.fn(workspace_id=mcp_env["ws_b"])
        assert not any(s["session_id"] == sid for s in result_b)

    @pytest.mark.asyncio
    async def test_mcp_create_duplicate_session_returns_error(self, mcp_env):
        from memmachine.server.api_v2.mcp import McpResponse, mcp_create_session

        result = await mcp_create_session.fn(
            session_id="chat-1",
            workspace_id=mcp_env["ws_a"],
        )
        assert isinstance(result, McpResponse)
        assert result.status == 409

    @pytest.mark.asyncio
    async def test_mcp_create_session_empty_id_returns_error(self, mcp_env):
        from memmachine.server.api_v2.mcp import McpResponse, mcp_create_session

        result = await mcp_create_session.fn(
            session_id="",
            workspace_id=mcp_env["ws_a"],
        )
        assert isinstance(result, McpResponse)
        assert result.status == 400


# ===========================================================================
# 9. MULTI-PEER VISIBILITY (same workspace)
# ===========================================================================


class TestMultiPeerVisibility:
    """Both Alice and Bob can see shared workspace data."""

    @pytest.mark.asyncio
    async def test_alice_and_bob_see_same_sessions(self, client):
        c, env = client
        ws = env["ws_a"]

        r_alice = await c.get(
            f"/api/v2/workspaces/{ws}/sessions",
            headers=_h(env["tokens"]["alice"]),
        )
        r_bob = await c.get(
            f"/api/v2/workspaces/{ws}/sessions",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r_alice.status_code == 200
        assert r_bob.status_code == 200

        alice_sids = {s["session_id"] for s in r_alice.json()}
        bob_sids = {s["session_id"] for s in r_bob.json()}
        assert alice_sids == bob_sids

    @pytest.mark.asyncio
    async def test_alice_and_bob_see_same_peers(self, client):
        c, env = client
        ws = env["ws_a"]

        r_alice = await c.get(
            f"/api/v2/workspaces/{ws}/peers",
            headers=_h(env["tokens"]["alice"]),
        )
        r_bob = await c.get(
            f"/api/v2/workspaces/{ws}/peers",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r_alice.status_code == 200
        assert r_bob.status_code == 200

        alice_pids = {p["peer_id"] for p in r_alice.json()}
        bob_pids = {p["peer_id"] for p in r_bob.json()}
        assert alice_pids == bob_pids

    @pytest.mark.asyncio
    async def test_write_peer_creates_session_visible_to_read_peer(self, client):
        c, env = client
        ws = env["ws_a"]
        sid = f"shared_{_uid()}"

        # Alice (WRITE) creates a session
        r_create = await c.post(
            f"/api/v2/workspaces/{ws}/sessions",
            headers=_h(env["tokens"]["alice"]),
            json={"session_id": sid, "description": "Shared session"},
        )
        assert r_create.status_code == 201

        # Bob (READ) can see it
        r_bob = await c.get(
            f"/api/v2/workspaces/{ws}/sessions/{sid}",
            headers=_h(env["tokens"]["bob"]),
        )
        assert r_bob.status_code == 200
        assert r_bob.json()["session_id"] == sid

    @pytest.mark.asyncio
    async def test_charlie_cannot_see_alice_created_session(self, client):
        c, env = client
        sid = f"private_{_uid()}"

        # Alice creates session in ws_a
        await c.post(
            f"/api/v2/workspaces/{env['ws_a']}/sessions",
            headers=_h(env["tokens"]["alice"]),
            json={"session_id": sid, "description": "Private"},
        )

        # Charlie (ws_b) cannot see it
        r = await c.get(
            f"/api/v2/workspaces/{env['ws_a']}/sessions/{sid}",
            headers=_h(env["tokens"]["charlie"]),
        )
        assert r.status_code == 403
