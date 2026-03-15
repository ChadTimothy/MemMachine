"""Memory management endpoints for MemMachine.

Provides operations for adding, searching, and deleting memories within a workspace.
"""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from memmachine.common.api.spec import (
    AddMemoriesSpec,
    DeleteMemoriesSpec,
    EpisodeIdT,
    FeatureIdT,
    MemoryMessage,
    SearchMemoriesSpec,
    SearchResult,
)
from memmachine.common.postgresql.models import ApiKeyScope
from memmachine.main.memmachine import ALL_MEMORY_TYPES, MemMachine
from memmachine.server.api_v2.service import (
    _add_messages_to,
    _delete_memories,
    _search_target_memories,
)
from datetime import datetime

logger = logging.getLogger(__name__)

memory_router = APIRouter(prefix="/workspaces/{workspace_id}/memories", tags=["Memories"])


# ---------- Pydantic models ----------


class AddMemoryRequest(BaseModel):
    """Request body for adding a memory."""

    content: str = Field(description="Content of the memory")
    session_id: str | None = Field(default=None, description="Session ID if applicable")
    peer_id: str | None = Field(default=None, description="Producer peer ID (optional override)")
    role: str = Field(default="user", description="Role of the message producer")
    metadata: dict[str, Any] | None = Field(default=None, description="Optional metadata")


class SearchMemoryRequest(BaseModel):
    """Request body for searching memories."""

    query: str = Field(description="Search query")
    session_ids: list[str] | None = Field(default=None, description="Limit search to specific sessions")
    top_k: int = Field(default=20, description="Number of results to return")
    expand_context: int = Field(default=0, description="Number of context messages to expand")
    score_threshold: float | None = Field(default=None, description="Minimum similarity score")
    filters: dict[str, Any] | None = Field(default=None, description="Additional filters")


class DeleteMemoryRequest(BaseModel):
    """Request body for deleting memories."""

    episodic_memory_uids: list[EpisodeIdT] | None = Field(default=None, description="List of episodic memory IDs to delete")
    semantic_memory_uids: list[FeatureIdT] | None = Field(default=None, description="List of semantic memory IDs to delete")
    session_id: str | None = Field(default=None, description="Session ID scope")


# ---------- Dependency helpers ----------


async def _get_memmachine(request: Request) -> MemMachine:
    """Extract MemMachine from app state."""
    if not hasattr(request.app.state, "mem_machine"):
         raise RuntimeError("MemMachine not initialized/attached to app.state")
    return request.app.state.mem_machine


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


@memory_router.post(
    "/add",
    status_code=201,
    description="Add a memory to the workspace.",
)
async def add_memory(
    workspace_id: str,
    spec: AddMemoryRequest,
    request: Request,
    memmachine: MemMachine = Depends(_get_memmachine),
) -> dict[str, str]:
    """Add a memory."""
    _ensure_access(request, workspace_id, ApiKeyScope.WRITE)

    # Determine producer peer_id
    caller_peer_id = getattr(request.state, "peer_id", "unknown_peer")
    producer_id = spec.peer_id or caller_peer_id

    session_id = spec.session_id or "default_session"
    
    internal_spec = AddMemoriesSpec(
        org_id=workspace_id,
        project_id=session_id,
        messages=[
            MemoryMessage(
                content=spec.content,
                producer=producer_id,
                role=spec.role,
                timestamp=datetime.now().astimezone(),
                metadata={
                    "peer_id": producer_id,
                    "workspace_id": workspace_id,
                    **(spec.metadata or {}),
                },
            )
        ],
        types=ALL_MEMORY_TYPES,
    )

    try:
        await _add_messages_to(
            target_memories=ALL_MEMORY_TYPES,
            spec=internal_spec,
            memmachine=memmachine,
            workspace_id=workspace_id,
        )
    except Exception as e:
        logger.exception("Failed to add memory")
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=500, detail=str(e)) from e

    return {"status": "success"}


@memory_router.post(
    "/search",
    response_model=SearchResult,
    description="Search memories in the workspace.",
)
async def search_memory(
    workspace_id: str,
    spec: SearchMemoryRequest,
    request: Request,
    memmachine: MemMachine = Depends(_get_memmachine),
) -> SearchResult:
    """Search memories."""
    _ensure_access(request, workspace_id, ApiKeyScope.READ)

    caller_peer_id = getattr(request.state, "peer_id", None)

    session_id_val = spec.session_ids[0] if spec.session_ids else "default_session"
    
    internal_spec = SearchMemoriesSpec(
        org_id=workspace_id,
        project_id=session_id_val,
        # session_ids=spec.session_ids, # Pass list if supported by updated Spec - NOT supported by _WithOrgAndProj
        query=spec.query,
        top_k=spec.top_k,
        expand_context=spec.expand_context,
        score_threshold=spec.score_threshold,
        filter="", # TODO: implement complex filter parsing from spec.filters dict
        types=ALL_MEMORY_TYPES,
        observer_peer_id=caller_peer_id,
    )

    try:
        result = await _search_target_memories(
            target_memories=ALL_MEMORY_TYPES,
            spec=internal_spec,
            memmachine=memmachine,
            workspace_id=workspace_id,
        )
        return result
    except Exception as e:
        logger.exception("Failed to search memory")
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=500, detail=str(e)) from e


@memory_router.post(
    "/delete",
    status_code=204,
    description="Delete memories from the workspace.",
)
async def delete_memory(
    workspace_id: str,
    spec: DeleteMemoryRequest,
    request: Request,
    memmachine: MemMachine = Depends(_get_memmachine),
) -> None:
    """Delete memories."""
    _ensure_access(request, workspace_id, ApiKeyScope.WRITE)

    session_id = spec.session_id or ""

    internal_spec = DeleteMemoriesSpec(
        org_id=workspace_id,
        project_id=session_id,
        episodic_memory_uids=spec.episodic_memory_uids or [],
        semantic_memory_uids=spec.semantic_memory_uids or [],
    )

    try:
        await _delete_memories(internal_spec, memmachine)
    except Exception as e:
        logger.exception("Failed to delete memory")
        from starlette.exceptions import HTTPException
        raise HTTPException(status_code=500, detail=str(e)) from e
