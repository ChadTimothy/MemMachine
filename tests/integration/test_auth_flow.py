"""Integration tests for the authentication middleware and auth API endpoints.

Tests cover:
- Missing auth header → 401
- Invalid / malformed API key → 401
- Valid API key → 200 + correct context injection
- Expired API key → 401
- Revoked API key → 401
- Scope enforcement (read-only key cannot hit admin endpoints)
- Auth bypassed for public endpoints (health, metrics)
"""

import uuid
from datetime import timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from memmachine.common.postgresql.models import ApiKeyScope
from memmachine.peer.peer_manager import PeerManager
from memmachine.workspace.workspace_manager import WorkspaceManager
from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
    FalkorDBVectorGraphStoreParams,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def workspace_and_peer(sqlalchemy_pg_engine, falkordb_config):
    """Create a workspace + peer for testing, clean up after."""
    falkor_params = FalkorDBVectorGraphStoreParams(
        host=falkordb_config["host"],
        port=falkordb_config["port"],
        password=falkordb_config["password"],
        graph_name=f"test_auth_{uuid.uuid4().hex[:8]}",
    )
    ws_mgr = WorkspaceManager(falkor_params, sqlalchemy_pg_engine)
    peer_mgr = PeerManager(sqlalchemy_pg_engine)

    workspace_id = f"ws-auth-{uuid.uuid4().hex[:8]}"
    peer_id = f"peer-auth-{uuid.uuid4().hex[:8]}"

    await ws_mgr.create_workspace(
        workspace_id=workspace_id,
        name="Auth Test Workspace",
    )
    await peer_mgr.create_peer(
        workspace_id=workspace_id,
        peer_id=peer_id,
        name="Auth Test Peer",
    )

    yield {
        "workspace_id": workspace_id,
        "peer_id": peer_id,
        "ws_mgr": ws_mgr,
        "peer_mgr": peer_mgr,
    }

    # Cleanup
    await peer_mgr.delete_peer(workspace_id, peer_id)
    await ws_mgr.delete_workspace(workspace_id)


@pytest_asyncio.fixture
async def admin_key(workspace_and_peer):
    """Create an API key with ADMIN + READ + WRITE scopes."""
    ctx = workspace_and_peer
    api_key, plaintext = await ctx["peer_mgr"].create_api_key(
        workspace_id=ctx["workspace_id"],
        peer_id=ctx["peer_id"],
        name="admin-key",
        scopes=[ApiKeyScope.ADMIN, ApiKeyScope.READ, ApiKeyScope.WRITE],
    )
    return plaintext


@pytest_asyncio.fixture
async def read_only_key(workspace_and_peer):
    """Create an API key with only READ scope."""
    ctx = workspace_and_peer
    api_key, plaintext = await ctx["peer_mgr"].create_api_key(
        workspace_id=ctx["workspace_id"],
        peer_id=ctx["peer_id"],
        name="read-only-key",
        scopes=[ApiKeyScope.READ],
    )
    return plaintext


@pytest_asyncio.fixture
async def expired_key(workspace_and_peer):
    """Create an API key that has already expired."""
    ctx = workspace_and_peer
    api_key, plaintext = await ctx["peer_mgr"].create_api_key(
        workspace_id=ctx["workspace_id"],
        peer_id=ctx["peer_id"],
        name="expired-key",
        scopes=[ApiKeyScope.READ],
        expires_delta=timedelta(seconds=-1),  # Already expired
    )
    return plaintext


@pytest_asyncio.fixture
async def app_with_auth(sqlalchemy_pg_engine, workspace_and_peer):
    """Create a minimal FastAPI app with AuthMiddleware wired to a real PeerManager."""
    from fastapi import FastAPI, Request
    from memmachine.server.auth_middleware import AuthMiddleware
    from memmachine.server.api_v2.auth import auth_router

    app = FastAPI()

    # Store peer_manager on app.state so the middleware can find it.
    app.state.peer_manager = workspace_and_peer["peer_mgr"]

    app.add_middleware(AuthMiddleware)

    # Include the auth router for testing auth endpoints.
    app.include_router(auth_router, prefix="/api/v2")

    # Add a simple protected test endpoint.
    @app.get("/api/v2/protected")
    async def protected(request: Request):
        return {
            "workspace_id": request.state.workspace_id,
            "peer_id": request.state.peer_id,
            "scopes": [s.value for s in request.state.scopes],
        }

    # Add health as a public endpoint.
    @app.get("/api/v2/health")
    async def health():
        return {"status": "healthy"}

    return app


@pytest_asyncio.fixture
async def client(app_with_auth):
    """AsyncClient bound to the test app."""
    transport = ASGITransport(app=app_with_auth)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_public_endpoint_no_auth_required(client):
    """Health endpoint should be accessible without any auth header."""
    resp = await client.get("/api/v2/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_missing_auth_header(client):
    """Protected endpoint without Authorization header → 401."""
    resp = await client.get("/api/v2/protected")
    assert resp.status_code == 401
    assert "Missing" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_malformed_auth_header(client):
    """Authorization header without 'Bearer ' prefix → 401."""
    resp = await client.get(
        "/api/v2/protected",
        headers={"Authorization": "Basic abc123"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_invalid_key_format(client):
    """Bearer token without a '.' separator → 401."""
    resp = await client.get(
        "/api/v2/protected",
        headers={"Authorization": "Bearer no-dot-here"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_wrong_secret(client):
    """Valid key_id but wrong secret → 401."""
    resp = await client.get(
        "/api/v2/protected",
        headers={"Authorization": "Bearer fake_id.wrong_secret"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_valid_admin_key(client, admin_key, workspace_and_peer):
    """Valid admin key should pass auth and inject correct context."""
    resp = await client.get(
        "/api/v2/protected",
        headers={"Authorization": f"Bearer {admin_key}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["workspace_id"] == workspace_and_peer["workspace_id"]
    assert data["peer_id"] == workspace_and_peer["peer_id"]
    assert "admin" in data["scopes"]
    assert "read" in data["scopes"]
    assert "write" in data["scopes"]


@pytest.mark.asyncio
async def test_read_only_key_passes_auth(client, read_only_key):
    """Read-only key should pass basic authentication."""
    resp = await client.get(
        "/api/v2/protected",
        headers={"Authorization": f"Bearer {read_only_key}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["scopes"] == ["read"]


@pytest.mark.asyncio
async def test_expired_key_rejected(client, expired_key):
    """Expired API key → 401."""
    resp = await client.get(
        "/api/v2/protected",
        headers={"Authorization": f"Bearer {expired_key}"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_revoked_key_rejected(client, workspace_and_peer, admin_key):
    """After revoking a key it should be rejected."""
    ctx = workspace_and_peer
    key_id = admin_key.split(".")[0]
    await ctx["peer_mgr"].revoke_api_key(ctx["workspace_id"], key_id)

    resp = await client.get(
        "/api/v2/protected",
        headers={"Authorization": f"Bearer {admin_key}"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_validate_endpoint(client, read_only_key):
    """The /auth/keys/validate endpoint should introspect a key."""
    # Validate endpoint itself is protected; use a key to call it.
    resp = await client.post(
        "/api/v2/auth/keys/validate",
        json={"key": read_only_key},
        headers={"Authorization": f"Bearer {read_only_key}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["valid"] is True
    assert data["scopes"] == ["read"]


@pytest.mark.asyncio
async def test_validate_endpoint_invalid_key(client, admin_key):
    """Validate should return valid=False for a bogus key."""
    resp = await client.post(
        "/api/v2/auth/keys/validate",
        json={"key": "bogus.key"},
        headers={"Authorization": f"Bearer {admin_key}"},
    )
    assert resp.status_code == 200
    assert resp.json()["valid"] is False


@pytest.mark.asyncio
async def test_create_key_requires_admin_scope(client, read_only_key, workspace_and_peer):
    """Creating a key without ADMIN scope → 403."""
    resp = await client.post(
        "/api/v2/auth/keys",
        json={
            "workspace_id": workspace_and_peer["workspace_id"],
            "peer_id": workspace_and_peer["peer_id"],
            "name": "should-fail",
        },
        headers={"Authorization": f"Bearer {read_only_key}"},
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_create_key_with_admin_scope(client, admin_key, workspace_and_peer):
    """Admin key should be able to create new keys."""
    resp = await client.post(
        "/api/v2/auth/keys",
        json={
            "workspace_id": workspace_and_peer["workspace_id"],
            "peer_id": workspace_and_peer["peer_id"],
            "name": "new-key",
            "scopes": ["read", "write"],
        },
        headers={"Authorization": f"Bearer {admin_key}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "." in data["secret"]
    assert data["workspace_id"] == workspace_and_peer["workspace_id"]
    assert set(data["scopes"]) == {"read", "write"}
