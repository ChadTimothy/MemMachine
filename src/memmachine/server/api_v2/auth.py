"""API key management endpoints for MemMachine.

Provides CRUD operations for API keys, gated by admin-scope
authentication via the AuthMiddleware.
"""

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from memmachine.common.errors import ResourceNotFoundError
from memmachine.common.postgresql.models import ApiKeyScope
from memmachine.peer.peer_manager import PeerManager

logger = logging.getLogger(__name__)

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])


# ---------- Pydantic models ----------


class CreateApiKeyRequest(BaseModel):
    """Request body for creating an API key."""

    workspace_id: str = Field(description="Workspace the key belongs to")
    peer_id: str | None = Field(
        default=None,
        description="Optional peer the key is scoped to (None = workspace admin key)",
    )
    name: str | None = Field(default=None, description="Human-readable label")
    scopes: list[ApiKeyScope] | None = Field(
        default=None,
        description="Scopes granted to this key (default: [READ])",
    )
    expires_in_days: int | None = Field(
        default=None,
        description="Days until key expires (None = no expiry)",
    )


class CreateApiKeyResponse(BaseModel):
    """Response containing the plaintext API key (shown only once)."""

    key_id: str
    secret: str = Field(
        description="Full key string (key_id.secret). Store securely — "
        "this is the only time it is returned."
    )
    workspace_id: str
    peer_id: str | None
    scopes: list[ApiKeyScope]


class ValidateApiKeyRequest(BaseModel):
    """Request body for introspecting / validating an API key."""

    key: str = Field(description="Full API key string (key_id.secret)")


class ValidateApiKeyResponse(BaseModel):
    """Introspection result."""

    valid: bool
    key_id: str | None = None
    workspace_id: str | None = None
    peer_id: str | None = None
    scopes: list[ApiKeyScope] | None = None


class RevokeApiKeyRequest(BaseModel):
    """Request body for revoking an API key."""

    key_id: str = Field(description="The key_id to revoke")
    workspace_id: str = Field(description="Workspace the key belongs to")


# ---------- Dependency helpers ----------


async def _get_peer_manager(request: Request) -> PeerManager:
    """Extract PeerManager from app state — always required."""
    return request.app.state.peer_manager


def _require_admin_scope(request: Request) -> None:
    """Raise 403 if the caller does not have ADMIN scope.

    This is a lightweight check — the heavy lifting (token validation)
    is already done by :class:`AuthMiddleware`.
    """
    scopes: list[ApiKeyScope] | None = getattr(request.state, "scopes", None)
    if scopes is None or ApiKeyScope.ADMIN not in scopes:
        from starlette.exceptions import HTTPException

        raise HTTPException(status_code=403, detail="Admin scope required")


class ListApiKeyItem(BaseModel):
    """Single API key in the list response (no secret/hash exposed)."""

    key_id: str
    workspace_id: str
    peer_id: str | None
    name: str | None
    scopes: list[ApiKeyScope]
    created_at: str | None = None
    expires_at: str | None = None
    last_used_at: str | None = None


# ---------- Endpoints ----------


@auth_router.get(
    "/keys",
    response_model=list[ListApiKeyItem],
    description="List API keys for a workspace. Requires ADMIN scope.",
)
async def list_api_keys(
    workspace_id: str,
    request: Request,
    peer_id: str | None = None,
    include_revoked: bool = False,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> list[ListApiKeyItem]:
    """List API keys for a workspace, optionally filtered by peer."""
    _require_admin_scope(request)

    keys = await peer_manager.list_api_keys(
        workspace_id=workspace_id,
        peer_id=peer_id,
        include_revoked=include_revoked,
    )
    return [
        ListApiKeyItem(
            key_id=k.key_id,
            workspace_id=k.workspace_id,
            peer_id=k.peer_id,
            name=k.name,
            scopes=k.scopes,
            created_at=k.created_at.isoformat() if k.created_at else None,
            expires_at=k.expires_at.isoformat() if k.expires_at else None,
            last_used_at=k.last_used_at.isoformat() if k.last_used_at else None,
        )
        for k in keys
    ]


@auth_router.post(
    "/keys",
    status_code=201,
    response_model=CreateApiKeyResponse,
    description="Create a new API key. Requires ADMIN scope.",
)
async def create_api_key(
    spec: CreateApiKeyRequest,
    request: Request,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> CreateApiKeyResponse:
    """Create an API key and return the plaintext secret once."""
    _require_admin_scope(request)

    expires_delta = (
        timedelta(days=spec.expires_in_days)
        if spec.expires_in_days is not None
        else None
    )

    try:
        api_key, plaintext = await peer_manager.create_api_key(
            workspace_id=spec.workspace_id,
            peer_id=spec.peer_id,
            name=spec.name,
            scopes=spec.scopes,
            expires_delta=expires_delta,
        )
    except ResourceNotFoundError as exc:
        from starlette.exceptions import HTTPException

        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return CreateApiKeyResponse(
        key_id=api_key.key_id,
        secret=plaintext,
        workspace_id=api_key.workspace_id,
        peer_id=api_key.peer_id,
        scopes=api_key.scopes,
    )


@auth_router.post(
    "/keys/validate",
    response_model=ValidateApiKeyResponse,
    description="Introspect / validate an API key.",
)
async def validate_api_key(
    spec: ValidateApiKeyRequest,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> ValidateApiKeyResponse:
    """Return introspection details for an API key."""
    api_key = await peer_manager.validate_api_key(spec.key)
    if api_key is None:
        return ValidateApiKeyResponse(valid=False)
    return ValidateApiKeyResponse(
        valid=True,
        key_id=api_key.key_id,
        workspace_id=api_key.workspace_id,
        peer_id=api_key.peer_id,
        scopes=api_key.scopes,
    )


@auth_router.post(
    "/keys/revoke",
    status_code=204,
    description="Revoke an API key. Requires ADMIN scope.",
)
async def revoke_api_key(
    spec: RevokeApiKeyRequest,
    request: Request,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> None:
    """Revoke (soft-delete) an API key."""
    _require_admin_scope(request)

    try:
        await peer_manager.revoke_api_key(
            workspace_id=spec.workspace_id,
            key_id=spec.key_id,
        )
    except ResourceNotFoundError as exc:
        from starlette.exceptions import HTTPException

        raise HTTPException(status_code=404, detail=str(exc)) from exc
