"""Peer management endpoints for MemMachine.

Provides CRUD operations for peers within a workspace.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from memmachine.common.errors import ResourceAlreadyExistsError, ResourceNotFoundError
from memmachine.common.postgresql.models import ApiKeyScope, PeerType
from memmachine.peer.peer_manager import PeerManager

logger = logging.getLogger(__name__)

peer_router = APIRouter(prefix="/workspaces/{workspace_id}/peers", tags=["Peers"])


# ---------- Pydantic models ----------


class CreatePeerRequest(BaseModel):
    """Request body for creating a peer."""

    peer_id: str = Field(description="Unique identifier for the peer within the workspace")
    type: PeerType = Field(default=PeerType.AGENT, description="Type of peer (user, agent, system)")
    name: str | None = Field(default=None, description="Human-readable name")
    observe_me: bool = Field(default=True, description="Whether this peer can be observed by others")
    metadata: dict[str, Any] | None = Field(default=None, description="Optional metadata")


class UpdatePeerRequest(BaseModel):
    """Request body for updating a peer."""

    name: str | None = Field(default=None, description="New human-readable name")
    observe_me: bool | None = Field(default=None, description="New observation setting")
    metadata: dict[str, Any] | None = Field(default=None, description="New metadata")


class PeerResponse(BaseModel):
    """Response containing peer details."""

    workspace_id: str
    peer_id: str
    type: PeerType
    name: str | None
    observe_me: bool
    user_metadata: dict[str, Any]
    created_at: Any
    updated_at: Any


# ---------- Dependency helpers ----------


async def _get_peer_manager(request: Request) -> PeerManager:
    """Extract PeerManager from app state."""
    return request.app.state.peer_manager


def _ensure_access(request: Request, workspace_id: str, scope: ApiKeyScope = ApiKeyScope.READ) -> None:
    """Check if the caller has access to the specified workspace and scope."""
    from starlette.exceptions import HTTPException

    caller_workspace_id = getattr(request.state, "workspace_id", None)
    caller_scopes = getattr(request.state, "scopes", [])

    # Global admin can do anything
    if ApiKeyScope.ADMIN in caller_scopes:
        return

    # Otherwise must be in the same workspace
    if caller_workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Access denied to this workspace")

    # If it's a write operation (create/update/delete), require WRITE scope
    if scope in [ApiKeyScope.WRITE, ApiKeyScope.ADMIN] and ApiKeyScope.WRITE not in caller_scopes:
         raise HTTPException(status_code=403, detail=f"Required scope: {scope.value}")


# ---------- Endpoints ----------


@peer_router.post(
    "",
    status_code=201,
    response_model=PeerResponse,
    description="Create a new peer in the workspace.",
)
async def create_peer(
    workspace_id: str,
    spec: CreatePeerRequest,
    request: Request,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> PeerResponse:
    """Create a new peer."""
    _ensure_access(request, workspace_id, ApiKeyScope.WRITE)

    try:
        peer = await peer_manager.create_peer(
            workspace_id=workspace_id,
            peer_id=spec.peer_id,
            peer_type=spec.type,
            name=spec.name,
            observe_me=spec.observe_me,
            metadata=spec.metadata,
        )
    except ResourceAlreadyExistsError as exc:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ResourceNotFoundError as exc:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return PeerResponse(
        workspace_id=peer.workspace_id,
        peer_id=peer.peer_id,
        type=peer.type,
        name=peer.name,
        observe_me=peer.observe_me,
        user_metadata=peer.user_metadata,
        created_at=peer.created_at,
        updated_at=peer.updated_at,
    )


@peer_router.get(
    "",
    response_model=list[PeerResponse],
    description="List all peers in the workspace.",
)
async def list_peers(
    workspace_id: str,
    request: Request,
    type: PeerType | None = None,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> list[PeerResponse]:
    """List all peers in a workspace."""
    _ensure_access(request, workspace_id, ApiKeyScope.READ)

    peers = await peer_manager.list_peers(workspace_id=workspace_id, peer_type=type)
    return [
        PeerResponse(
            workspace_id=p.workspace_id,
            peer_id=p.peer_id,
            type=p.type,
            name=p.name,
            observe_me=p.observe_me,
            user_metadata=p.user_metadata,
            created_at=p.created_at,
            updated_at=p.updated_at,
        )
        for p in peers
    ]


@peer_router.get(
    "/{peer_id}",
    response_model=PeerResponse,
    description="Get peer details.",
)
async def get_peer(
    workspace_id: str,
    peer_id: str,
    request: Request,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> PeerResponse:
    """Get peer details."""
    _ensure_access(request, workspace_id, ApiKeyScope.READ)

    peer = await peer_manager.get_peer(workspace_id, peer_id)
    if peer is None:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=404, detail=f"Peer {peer_id} not found")

    return PeerResponse(
        workspace_id=peer.workspace_id,
        peer_id=peer.peer_id,
        type=peer.type,
        name=peer.name,
        observe_me=peer.observe_me,
        user_metadata=peer.user_metadata,
        created_at=peer.created_at,
        updated_at=peer.updated_at,
    )


@peer_router.patch(
    "/{peer_id}",
    response_model=PeerResponse,
    description="Update peer details.",
)
async def update_peer(
    workspace_id: str,
    peer_id: str,
    spec: UpdatePeerRequest,
    request: Request,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> PeerResponse:
    """Update a peer."""
    _ensure_access(request, workspace_id, ApiKeyScope.WRITE)

    try:
        peer = await peer_manager.update_peer(
            workspace_id=workspace_id,
            peer_id=peer_id,
            name=spec.name,
            observe_me=spec.observe_me,
            user_metadata=spec.metadata,
        )
    except ResourceNotFoundError as exc:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return PeerResponse(
        workspace_id=peer.workspace_id,
        peer_id=peer.peer_id,
        type=peer.type,
        name=peer.name,
        observe_me=peer.observe_me,
        user_metadata=peer.user_metadata,
        created_at=peer.created_at,
        updated_at=peer.updated_at,
    )


@peer_router.delete(
    "/{peer_id}",
    status_code=204,
    description="Delete a peer.",
)
async def delete_peer(
    workspace_id: str,
    peer_id: str,
    request: Request,
    peer_manager: PeerManager = Depends(_get_peer_manager),
) -> None:
    """Delete a peer."""
    _ensure_access(request, workspace_id, ApiKeyScope.WRITE)

    try:
        await peer_manager.delete_peer(workspace_id, peer_id)
    except ResourceNotFoundError as exc:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=404, detail=str(exc)) from exc
