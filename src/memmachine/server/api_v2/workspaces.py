"""Workspace management endpoints for MemMachine.

Provides CRUD operations for workspaces, gated by admin-scope
authentication via the AuthMiddleware.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from memmachine.common.errors import ResourceAlreadyExistsError, ResourceNotFoundError
from memmachine.workspace.workspace_manager import WorkspaceManager

logger = logging.getLogger(__name__)

workspace_router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


# ---------- Pydantic models ----------


class CreateWorkspaceRequest(BaseModel):
    """Request body for creating a workspace."""

    workspace_id: str = Field(description="Unique identifier for the workspace")
    name: str = Field(description="Human-readable name")
    description: str | None = Field(default=None, description="Optional description")
    config: dict[str, Any] | None = Field(
        default=None, description="Workspace-specific configuration"
    )


class WorkspaceResponse(BaseModel):
    """Response containing workspace details."""

    workspace_id: str
    name: str
    description: str | None
    config: dict[str, Any]
    created_at: Any
    updated_at: Any


# ---------- Dependency helpers ----------


async def _get_workspace_manager(request: Request) -> WorkspaceManager:
    """Extract WorkspaceManager from app state."""
    return request.app.state.workspace_manager


def _require_admin_scope(request: Request) -> None:
    """Raise 403 if the caller does not have ADMIN scope."""
    from memmachine.common.postgresql.models import ApiKeyScope
    from starlette.exceptions import HTTPException

    scopes = getattr(request.state, "scopes", None)
    if scopes is None or ApiKeyScope.ADMIN not in scopes:
        raise HTTPException(status_code=403, detail="Admin scope required")


# ---------- Endpoints ----------


@workspace_router.post(
    "",
    status_code=201,
    response_model=WorkspaceResponse,
    description="Create a new workspace. Requires ADMIN scope.",
)
async def create_workspace(
    spec: CreateWorkspaceRequest,
    request: Request,
    workspace_manager: WorkspaceManager = Depends(_get_workspace_manager),
) -> WorkspaceResponse:
    """Create a new workspace."""
    _require_admin_scope(request)

    try:
        workspace = await workspace_manager.create_workspace(
            workspace_id=spec.workspace_id,
            name=spec.name,
            description=spec.description,
            config=spec.config,
        )
    except ResourceAlreadyExistsError as exc:
        from starlette.exceptions import HTTPException

        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return WorkspaceResponse(
        workspace_id=workspace.workspace_id,
        name=workspace.name,
        description=workspace.description,
        config=workspace.config,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )


@workspace_router.get(
    "",
    response_model=list[WorkspaceResponse],
    description="List all workspaces. Requires ADMIN scope.",
)
async def list_workspaces(
    request: Request,
    workspace_manager: WorkspaceManager = Depends(_get_workspace_manager),
) -> list[WorkspaceResponse]:
    """List all workspaces."""
    _require_admin_scope(request)

    workspaces = await workspace_manager.list_workspaces()
    return [
        WorkspaceResponse(
            workspace_id=w.workspace_id,
            name=w.name,
            description=w.description,
            config=w.config,
            created_at=w.created_at,
            updated_at=w.updated_at,
        )
        for w in workspaces
    ]


@workspace_router.get(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
    description="Get workspace details. Requires ADMIN scope or belonging to workspace.",
)
async def get_workspace(
    workspace_id: str,
    request: Request,
    workspace_manager: WorkspaceManager = Depends(_get_workspace_manager),
) -> WorkspaceResponse:
    """Get workspace details."""
    # Check if admin OR if the key belongs to this workspace
    caller_workspace_id = getattr(request.state, "workspace_id", None)
    from memmachine.common.postgresql.models import ApiKeyScope
    from starlette.exceptions import HTTPException

    scopes = getattr(request.state, "scopes", [])
    if ApiKeyScope.ADMIN not in scopes and caller_workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Access denied to this workspace")

    workspace = await workspace_manager.get_workspace(workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail=f"Workspace {workspace_id} not found")

    return WorkspaceResponse(
        workspace_id=workspace.workspace_id,
        name=workspace.name,
        description=workspace.description,
        config=workspace.config,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )


@workspace_router.delete(
    "/{workspace_id}",
    status_code=204,
    description="Delete a workspace. Requires ADMIN scope.",
)
async def delete_workspace(
    workspace_id: str,
    request: Request,
    workspace_manager: WorkspaceManager = Depends(_get_workspace_manager),
) -> None:
    """Delete a workspace."""
    _require_admin_scope(request)

    try:
        await workspace_manager.delete_workspace(workspace_id)
    except ResourceNotFoundError as exc:
        from starlette.exceptions import HTTPException

        raise HTTPException(status_code=404, detail=str(exc)) from exc
