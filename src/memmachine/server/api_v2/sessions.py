"""Session management endpoints for MemMachine.

Provides CRUD operations for sessions within a workspace.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from memmachine.common.errors import SessionAlreadyExistsError, SessionNotFoundError
from memmachine.common.postgresql.models import ApiKeyScope
from memmachine.session.session_manager import SessionManager
from memmachine.common.configuration.episodic_config import EpisodicMemoryConf

logger = logging.getLogger(__name__)

session_router = APIRouter(prefix="/workspaces/{workspace_id}/sessions", tags=["Sessions"])


# ---------- Pydantic models ----------


class CreateSessionRequest(BaseModel):
    """Request body for creating a session."""

    session_id: str = Field(description="Unique identifier for the session within the workspace")
    description: str = Field(default="", description="Description of the session")
    metadata: dict[str, Any] | None = Field(default=None, description="Optional metadata")
    config: dict[str, Any] | None = Field(default=None, description="Session configuration")
    params: dict[str, Any] | None = Field(default=None, description="Episodic memory configuration params")


class SessionResponse(BaseModel):
    """Response containing session details."""

    workspace_id: str
    session_id: str
    description: str
    user_metadata: dict[str, Any]
    created_at: Any
    updated_at: Any


# ---------- Dependency helpers ----------


async def _get_session_manager(request: Request) -> SessionManager:
    """Extract SessionManager from app state, falling back to MemMachine._resources."""
    if not hasattr(request.app.state, "session_manager"):
         # specific handling if not present, likely raise 500 or init on demand?
         # For peer/workspace manager we put them in state.
         # Let's assume we will add it to state in mcp.py lifespan.
         raise RuntimeError("SessionManager not initialized/attached to app.state")
    return request.app.state.session_manager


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


@session_router.post(
    "",
    status_code=201,
    response_model=SessionResponse,
    description="Create a new session in the workspace.",
)
async def create_session(
    workspace_id: str,
    spec: CreateSessionRequest,
    request: Request,
    session_manager: SessionManager = Depends(_get_session_manager),
) -> SessionResponse:
    """Create a new session."""
    _ensure_access(request, workspace_id, ApiKeyScope.WRITE)

    try:
        # Construct session_key = workspace_id/session_id
        session_key = f"{workspace_id}/{spec.session_id}"
        
        # Default empty config/params if not provided
        config = spec.config or {}
        params_dict = (spec.params or {}).copy()
        
        # Inject session_key if not present
        if "session_key" not in params_dict:
             params_dict["session_key"] = session_key

        # Convert params dict to EpisodicMemoryConf
        # If empty, defaults are used.
        episodic_conf = EpisodicMemoryConf(**params_dict)

        await session_manager.create_new_session(
            session_key=session_key,
            configuration=config,
            param=episodic_conf,
            description=spec.description,
            metadata=spec.metadata or {},
        )
        
        # We need to return the created session object. 
        # get_session_info returns info, but not full DB object props like timestamps clearly.
        # But we can reconstruct partial response or fetch it.
        # The manager doesn't return the object on create.
        # Let's fetch it.
        info = await session_manager.get_session_info(session_key)
        if not info:
             raise RuntimeError("Failed to retrieve created session")

        # SessionInfo doesn't have timestamps?
        # create_new_session inserts timestamps. 
        # list_sessions returns SQL models which have timestamps.
        # Maybe we should use list_sessions filtered? Or get_session_info needs update?
        # For now, let's just return what we have, timestamps might be missing in SessionInfo.
        # We can fetch via direct query or assume now().
        # Or better: update SessionManager to return the created/fetched object.
        
        # For this phase, I'll return mock timestamps or fetch via list logic if needed?
        # Actually I added list_sessions which returns Session models.
        # Let's use that logic to get the single session directly?
        # But list_sessions returns list.
        # I'll rely on a future improvement to get_session, for now returning partial or re-fetching via list loop (inefficient but safe).
        
        # Using list_sessions to find it (since I just added list_sessions)
        sessions = await session_manager.list_sessions(workspace_id)
        target = next((s for s in sessions if s.session_id == spec.session_id), None)
        if not target:
             raise RuntimeError("Created session not found")
             
        return SessionResponse(
            workspace_id=target.workspace_id,
            session_id=target.session_id,
            description=target.description or "",
            user_metadata=target.user_metadata or {},
            created_at=target.created_at,
            updated_at=target.updated_at,
        )

    except SessionAlreadyExistsError as exc:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@session_router.get(
    "",
    response_model=list[SessionResponse],
    description="List all sessions in the workspace.",
)
async def list_sessions(
    workspace_id: str,
    request: Request,
    session_manager: SessionManager = Depends(_get_session_manager),
) -> list[SessionResponse]:
    """List all sessions in a workspace."""
    _ensure_access(request, workspace_id, ApiKeyScope.READ)

    sessions = await session_manager.list_sessions(workspace_id)
    return [
        SessionResponse(
            workspace_id=s.workspace_id,
            session_id=s.session_id,
            description=s.description or "",
            user_metadata=s.user_metadata or {},
            created_at=s.created_at,
            updated_at=s.updated_at,
        )
        for s in sessions
    ]


@session_router.get(
    "/{session_id}",
    response_model=SessionResponse,
    description="Get session details.",
)
async def get_session(
    workspace_id: str,
    session_id: str,
    request: Request,
    session_manager: SessionManager = Depends(_get_session_manager),
) -> SessionResponse:
    """Get session details."""
    _ensure_access(request, workspace_id, ApiKeyScope.READ)

    # TODO: add get_session_by_id to SessionManager for O(1) lookup
    sessions = await session_manager.list_sessions(workspace_id)
    target = next((s for s in sessions if s.session_id == session_id), None)
    
    if not target:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    return SessionResponse(
        workspace_id=target.workspace_id,
        session_id=target.session_id,
        description=target.description or "",
        user_metadata=target.user_metadata or {},
        created_at=target.created_at,
        updated_at=target.updated_at,
    )


@session_router.delete(
    "/{session_id}",
    status_code=204,
    description="Delete a session.",
)
async def delete_session(
    workspace_id: str,
    session_id: str,
    request: Request,
    session_manager: SessionManager = Depends(_get_session_manager),
) -> None:
    """Delete a session."""
    _ensure_access(request, workspace_id, ApiKeyScope.WRITE)

    session_key = f"{workspace_id}/{session_id}"
    try:
        await session_manager.delete_session(session_key)
    except SessionNotFoundError as exc:
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=404, detail=str(exc)) from exc
