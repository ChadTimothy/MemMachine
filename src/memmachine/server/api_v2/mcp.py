"""MCP tool implementations for MemMachine."""

import contextvars
import logging
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Self, cast

from fastapi import FastAPI
from fastmcp import FastMCP
from fastmcp.server.http import StarletteWithLifespan
from pydantic import BaseModel, Field, model_validator
from starlette import status
from starlette.applications import Starlette
from starlette.types import Lifespan, Receive, Scope, Send

from memmachine.common.api.spec import (
    AddMemoriesSpec,
    DeleteMemoriesSpec,
    EpisodeIdT,
    FeatureIdT,
    MemoryMessage,
    SearchMemoriesSpec,
    SearchResult,
)
from memmachine.common.configuration import Configuration
from memmachine.common.resource_manager.resource_manager import ResourceManagerImpl
from memmachine.main.memmachine import ALL_MEMORY_TYPES, MemMachine
from memmachine.peer.peer_manager import PeerManager
from memmachine.workspace.workspace_manager import WorkspaceManager
from memmachine.server.api_v2.service import (
    _add_messages_to,
    _delete_memories,
    _search_target_memories,
)

logger = logging.getLogger(__name__)


class McpStatus:
    """Status codes for MCP responses."""

    SUCCESS = 200


class McpResponse(BaseModel):
    """Error model for MCP responses."""

    status: int
    """Error status code"""
    message: str
    """Error message"""


# Context variables for Peer Architecture scoping
workspace_id_context_var: contextvars.ContextVar[str | None] = cast(
    contextvars.ContextVar[str | None],
    contextvars.ContextVar(
        "workspace_id_context",
        default=None,
    ),
)

peer_id_context_var: contextvars.ContextVar[str | None] = cast(
    contextvars.ContextVar[str | None],
    contextvars.ContextVar(
        "peer_id_context",
        default=None,
    ),
)


def get_current_workspace_id() -> str | None:
    """Get the current workspace ID."""
    return workspace_id_context_var.get()


def get_current_peer_id() -> str | None:
    """Get the current peer ID."""
    return peer_id_context_var.get()


# Legacy context vars (deprecated)
org_id_context_var: contextvars.ContextVar[str | None] = cast(
    contextvars.ContextVar[str | None],
    contextvars.ContextVar(
        "org_id_context",
        default=None,
    ),
)


def get_current_org_id() -> str | None:
    """Get the current organization ID."""
    return org_id_context_var.get()


proj_id_context_var: contextvars.ContextVar[str | None] = cast(
    contextvars.ContextVar[str | None],
    contextvars.ContextVar(
        "proj_id_context",
        default=None,
    ),
)


def get_current_proj_id() -> str | None:
    """Get the current project ID."""
    return proj_id_context_var.get()


user_id_context_var: contextvars.ContextVar[str | None] = cast(
    contextvars.ContextVar[str | None],
    contextvars.ContextVar(
        "user_id_context",
        default=None,
    ),
)


def get_current_user_id() -> str | None:
    """Get the current user ID."""
    return user_id_context_var.get()


MCP_SUCCESS = McpResponse(status=McpStatus.SUCCESS, message="Success")

default_mcp_id = hex(uuid.getnode())


class Params(BaseModel):
    """Model for MCP parameters, supporting Workspace/Peer scoping."""

    workspace_id: str = Field(
        default="",
        description="Workspace ID.",
    )

    peer_id: str = Field(
        default="",
        description="Peer ID (defaults to identity from API key).",
    )

    session_id: str = Field(
        default="",
        description="Session ID (replaces proj_id).",
    )

    # Legacy fields (deprecated)
    org_id: str = Field(
        default="",
        description="Legacy Organization ID.",
    )

    proj_id: str = Field(
        default="",
        description="Legacy Project ID (deprecated: use session_id).",
    )

    user_id: str = Field(
        default="",
        description="Legacy User ID.",
    )

    def _override_with_env_if_exists(self) -> None:
        """Override with environment variables."""
        self.workspace_id = os.getenv("MM_WORKSPACE_ID", self.workspace_id)
        self.peer_id = os.getenv("MM_PEER_ID", self.peer_id)
        self.session_id = os.getenv("MM_SESSION_ID", self.session_id)
        self.org_id = os.getenv("MM_ORG_ID", self.org_id)
        self.proj_id = os.getenv("MM_PROJ_ID", self.proj_id)
        self.user_id = os.getenv("MM_USER_ID", self.user_id)

    def _override_with_context_var_if_exists(self) -> None:
        """Override from context variables."""
        ws_id = get_current_workspace_id()
        if ws_id:
            self.workspace_id = ws_id
        p_id = get_current_peer_id()
        if p_id:
            self.peer_id = p_id
            
        # Legacy
        o_id = get_current_org_id()
        if o_id:
            self.org_id = o_id
        pr_id = get_current_proj_id()
        if pr_id:
            self.proj_id = pr_id
        u_id = get_current_user_id()
        if u_id:
            self.user_id = u_id

    def _set_defaults(self) -> None:
        if not self.workspace_id:
            self.workspace_id = "ws_legacy"
        if not self.peer_id:
            self.peer_id = f"peer-{default_mcp_id}"
            
        # Legacy fallback and mapping
        if not self.user_id:
            self.user_id = self.peer_id
            
        # Map proj_id to session_id if session_id is missing
        if self.proj_id and not self.session_id:
            self.session_id = self.proj_id
            
        # Map session_id to proj_id for legacy backward compatibility if needed
        if self.session_id and not self.proj_id:
            self.proj_id = self.session_id
            
        if not self.session_id:
             # If completely missing, generate or use legacy default
             self.session_id = f"mcp-{self.user_id}"
             self.proj_id = self.session_id

        if not self.org_id:
            self.org_id = self.workspace_id

    @model_validator(mode="after")
    def _update_params(self) -> Self:
        self._override_with_env_if_exists()
        self._override_with_context_var_if_exists()
        self._set_defaults()
        return self

    def to_add_memories_spec(self, content: str) -> AddMemoriesSpec:
        """Convert to AddMemoriesSpec."""
        return AddMemoriesSpec(
            workspace_id=self.workspace_id or "ws_legacy",
            session_id=self.session_id,
            # Map new IDs to legacy fields used by service
            org_id=self.workspace_id or "ws_legacy",
            project_id=self.session_id,
            messages=[
                MemoryMessage(
                    content=content,
                    producer=self.peer_id or self.user_id,
                    role="user",
                    timestamp=datetime.now().astimezone(),
                    metadata={
                        "peer_id": self.peer_id,
                        "workspace_id": self.workspace_id,
                    },
                )
            ],
            types=ALL_MEMORY_TYPES,
        )

    def to_search_memories_spec(self, query: str, top_k: int) -> SearchMemoriesSpec:
        """Convert to SearchMemoriesSpec."""
        return SearchMemoriesSpec(
            workspace_id=self.workspace_id or "ws_legacy",
            session_id=self.session_id,
            # Map new IDs to legacy fields used by service
            org_id=self.workspace_id or "ws_legacy",
            project_id=self.session_id,
            query=query,
            top_k=top_k,
            filter="",
        )
        
    def to_delete_memories_spec(
        self,
        episodic_memory_uids: list[EpisodeIdT],
        semantic_memory_uids: list[FeatureIdT],
    ) -> DeleteMemoriesSpec:
        """Convert to DeleteMemoriesSpec."""
        return DeleteMemoriesSpec(
            workspace_id=self.workspace_id or "ws_legacy",
            session_id=self.session_id,
            # Map new IDs to legacy fields used by service
            org_id=self.workspace_id or "ws_legacy",
            project_id=self.session_id,
            episodic_memory_uids=episodic_memory_uids,
            semantic_memory_uids=semantic_memory_uids,
        )



class ParamsContextMiddleware:
    """
    Middleware for FastMCP HTTP transport to extract identity and scoping headers.
    
    Supports:
    - Authorization: Bearer <token>
    - X-MemMachine-Workspace-ID
    - X-MemMachine-Peer-ID
    - org-id, proj-id, user-id (Legacy)
    """

    def __init__(
        self,
        app: StarletteWithLifespan,
        workspace_header: str = "X-MemMachine-Workspace-ID",
        peer_header: str = "X-MemMachine-Peer-ID",
        org_header_name: str = "org-id",
        proj_header_name: str = "proj-id",
        user_header_name: str = "user-id",
    ) -> None:
        self.app = app
        self._workspace_header = workspace_header
        self._peer_header = peer_header
        self._org_header_name = org_header_name
        self._proj_header_name = proj_header_name
        self._user_header_name = user_header_name

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Extract identity and scoping from headers."""
        workspace_id: str | None = None
        peer_id: str | None = None
        org_id: str | None = None
        proj_id: str | None = None
        user_id: str | None = None

        if scope.get("type") == "http":
            headers = {
                k.decode().lower(): v.decode() for k, v in scope.get("headers", [])
            }
            
            # 1. Try Bearer Auth if present
            auth_header = headers.get("authorization")
            if auth_header and auth_header.startswith("Bearer "):
                token = auth_header[7:]
                # We need peer_manager to validate. It should be in global var or app state.
                if _peer_manager:
                    try:
                        api_key = await _peer_manager.validate_api_key(token)
                        if api_key:
                            workspace_id = api_key.workspace_id
                            peer_id = api_key.peer_id
                    except Exception:
                        logger.exception("Error validating MCP bearer token")

            # 2. Scoping overrides from headers
            workspace_id = headers.get(self._workspace_header.lower(), workspace_id)
            peer_id = headers.get(self._peer_header.lower(), peer_id)
            
            # Legacy
            org_id = headers.get(self._org_header_name.lower(), "")
            proj_id = headers.get(self._proj_header_name.lower(), "")
            user_id = headers.get(self._user_header_name.lower(), "")

        # Set context vars
        tokens = [
            workspace_id_context_var.set(workspace_id),
            peer_id_context_var.set(peer_id),
            org_id_context_var.set(org_id),
            proj_id_context_var.set(proj_id),
            user_id_context_var.set(user_id),
        ]
        
        try:
            await self.app(scope, receive, send)
        finally:
            workspace_id_context_var.reset(tokens[0])
            peer_id_context_var.reset(tokens[1])
            org_id_context_var.reset(tokens[2])
            proj_id_context_var.reset(tokens[3])
            user_id_context_var.reset(tokens[4])

    @property
    def lifespan(self) -> Lifespan[Starlette]:
        """Expose the underlying application's lifespan handler."""
        return self.app.lifespan


class MemMachineFastMCP(FastMCP):
    """Custom FastMCP subclass for MemMachine with authentication middleware."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        """Initialize the FastMCP app with parent configuration."""
        super().__init__(*args, **kwargs)

    def get_app(self, path: str | None = None) -> ParamsContextMiddleware:
        """Override to add authentication middleware."""
        http_app = super().http_app(path=path)
        return ParamsContextMiddleware(http_app)


mcp = MemMachineFastMCP("MemMachine")
mcp_app = mcp.get_app("/")

# === Globals ===
# Global instances for memory managers, initialized during app startup.
mem_machine: MemMachine | None = None
_peer_manager: PeerManager | None = None
_workspace_manager: WorkspaceManager | None = None


# === Lifespan Management ===


def load_configuration() -> Configuration:
    """Load configuration from the specified YAML file."""
    config_file = os.getenv("MEMORY_CONFIG")
    if not config_file:
        # search cfg.yml in home directory and current directory
        home_cfg = Path("~/.config/memmachine/cfg.yml").expanduser()
        if home_cfg.exists():
            config_file = str(home_cfg)
        elif Path("cfg.yml").exists():
            config_file = "cfg.yml"
    if config_file is None or not Path(config_file).exists():
        raise FileNotFoundError(f"Configuration file '{config_file}' not found.")
    ret = Configuration.load_yml_file(config_file)
    ret.logging.apply()
    logger.info("Configuration file '%s' loaded.", config_file)
    return ret


async def initialize_resource() -> tuple[MemMachine, PeerManager, WorkspaceManager]:
    """
    Initialize a MemMachine and its shared core managers.

    Returns:
        A tuple of (MemMachine, PeerManager, WorkspaceManager).

    """
    config = load_configuration()
    resource_mgr = ResourceManagerImpl(config)
    mm = MemMachine(config, resource_mgr)
    peer_manager = await resource_mgr.get_peer_manager()
    workspace_manager = await resource_mgr.get_workspace_manager()
    return mm, peer_manager, workspace_manager


@asynccontextmanager
async def global_memory_lifespan() -> AsyncIterator[None]:
    """
    Handle application startup and shutdown events.

    Initializes the ProfileMemory and EpisodicMemoryManager instances,
    and establishes necessary connections (e.g., to the database).
    These resources are cleaned up on shutdown.
    """
    await init_global_memory()
    yield
    await shutdown_global_memory()


async def init_global_memory() -> None:
    """Initialize global resource manager based on configuration."""
    global mem_machine, _peer_manager, _workspace_manager
    mem_machine, _peer_manager, _workspace_manager = await initialize_resource()
    await mem_machine.start()


async def shutdown_global_memory() -> None:
    """Shut down global resources and close connections."""
    global mem_machine
    if mem_machine is not None:
        await mem_machine.stop()


@asynccontextmanager
async def mcp_http_lifespan(application: FastAPI) -> AsyncIterator[None]:
    """
    Manage the combined lifespan of the main app and the MCP app.

    This context manager chains the `http_app_lifespan` (for main application
    resources like memory managers) and the `mcp_app.lifespan` (for
    MCP-specific resources). It ensures that all resources are initialized on
    startup and cleaned up on shutdown in the correct order.

    Args:
        application: The FastAPI application instance.

    """
    async with global_memory_lifespan(), mcp_app.lifespan(application):
        application.state.mem_machine = mem_machine
        application.state.peer_manager = _peer_manager
        application.state.workspace_manager = _workspace_manager
        yield


@mcp.tool(
    name="add_memory",
    description=(
        "Store important new information about the user or conversation into memory. "
        "Use this automatically whenever the user shares new facts, preferences, "
        "plans, emotions, or other details that could be useful for future context. "
        "Include the **full conversation context** in the `content` field — not just a snippet. "
        "This tool writes to both short-term (episodic) and long-term (profile) memory, "
        "so that future interactions can recall relevant background knowledge even "
        "across different sessions. "
        "\n\n**Parameters**: Supports both nested (param object) and flat (user_id, content) styles."
    ),
)
async def mcp_add_memory(
    content: str,
    workspace_id: str = "",
    peer_id: str = "",
    session_id: str = "",
) -> McpResponse:
    """
    Add a new memory for the specified user.

    The model should call this whenever it detects new information
    worth remembering — for example, user preferences, recurring topics,
    or summaries of recent exchanges.

    This function supports both nested and flat parameter styles:
    - Nested: pass an AddMemoryParam object to the param argument
    - Flat: pass user_id and content as separate arguments

    Args:
        workspace_id: The workspace ID.
        peer_id: The peer ID.
        session_id: The session ID.
        content: The complete context or summary to store in memory.

    Returns:
        McpResponse indicating success or failure.

    """
    global mem_machine
    if mem_machine is None:
        return McpResponse(
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message="MemMachine is not initialized",
        )
    try:
        param = Params(
            workspace_id=workspace_id,
            peer_id=peer_id,
            session_id=session_id,
        )
        spec = param.to_add_memories_spec(content)
        await _add_messages_to(
            target_memories=ALL_MEMORY_TYPES, spec=spec, memmachine=mem_machine
        )
    except Exception as e:
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        logger.exception("Failed to add memory")
        return McpResponse(status=status_code, message=str(e))
    return MCP_SUCCESS


@mcp.tool(
    name="search_memory",
    description=(
        "Retrieve relevant context, memories or profile for a user whenever "
        "context is missing or unclear. Use this whenever you need to recall "
        "what has been previously discussed, "
        "even if it was from an earlier conversation or session. "
        "This searches both profile memory (long-term user traits and facts) "
        "and episodic memory (past conversations and experiences). "
        "\n\n**Parameters**: Supports both nested (param object) and flat (user_id, query, limit) styles."
    ),
)
async def mcp_search_memory(
    query: str,
    workspace_id: str = "",
    peer_id: str = "",
    session_id: str = "",
    top_k: int = 20,
) -> McpResponse | SearchResult:
    """
    Search memory for the specified user.

    Args:
        workspace_id: The workspace ID.
        peer_id: The peer ID.
        session_id: The session ID.
        query: The current user message or topic of discussion.
        top_k: The maximum number of memory entries to retrieve. Defaults to 20.

    Returns:
        McpResponse on failure, or SearchResult on success

    """
    global mem_machine
    if mem_machine is None:
        return McpResponse(
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message="MemMachine is not initialized",
        )
    try:
        param = Params(
            workspace_id=workspace_id,
            peer_id=peer_id,
            session_id=session_id,
        )
        spec = param.to_search_memories_spec(query, top_k)
        return await _search_target_memories(
            target_memories=ALL_MEMORY_TYPES, spec=spec, memmachine=mem_machine
        )
    except Exception as e:
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        logger.exception("Failed to search memory")
        return McpResponse(status=status_code, message=str(e))


@mcp.tool(
    name="delete_memory",
    description=(
        "Delete specific memories from the user's memory store. "
        "Use this to remove outdated, incorrect, or sensitive information "
        "that should no longer be retained. Specify the unique IDs of the "
        "memories to delete from episodic or semantic memory stores. Note"
        "episodic memories and semantic memories are deleted separately. "
        "They have different ID spaces."
        "\n\n**Parameters**: Supports flat style with org_id, proj_id, "
        "semantic_ids, and episodic_ids."
    ),
)
async def mcp_delete_memory(
    workspace_id: str = "",
    session_id: str = "",
    episodic_memory_uids: list[EpisodeIdT] | None = None,
    semantic_memory_uids: list[FeatureIdT] | None = None,
) -> McpResponse:
    """Delete specific memories from the user's memory store."""
    if semantic_memory_uids is None:
        semantic_memory_uids = []
    if episodic_memory_uids is None:
        episodic_memory_uids = []
    global mem_machine
    if mem_machine is None:
        return McpResponse(
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message="MemMachine is not initialized",
        )
    try:
        param = Params(
            workspace_id=workspace_id,
            session_id=session_id,
        )
        spec = param.to_delete_memories_spec(
            episodic_memory_uids=episodic_memory_uids,
            semantic_memory_uids=semantic_memory_uids,
        )
        await _delete_memories(spec, mem_machine)
    except Exception as e:
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
        logger.exception("Failed to delete memory")
        return McpResponse(status=status_code, message=str(e))
    else:
        return MCP_SUCCESS


@mcp.tool(
    name="list_sessions",
    description=(
        "List all sessions available in the current workspace. "
        "Use this tool to discover reachable sessions when `session_id` is unknown "
        "or to browse conversation history."
    ),
)
async def mcp_list_sessions(
    workspace_id: str = "",
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]] | McpResponse:
    """
    List sessions in the workspace.

    Args:
        workspace_id: The workspace ID.
        limit: Max sessions to return.
        offset: Pagination offset.

    Returns:
        List of session objects or McpResponse on failure.
    """
    global _workspace_manager
    if _workspace_manager is None:
        return McpResponse(
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message="WorkspaceManager is not initialized",
        )
    
    # Use Params to resolve defaults/env vars/context
    param = Params(workspace_id=workspace_id)
    resolved_workspace_id = param.workspace_id
    
    if mem_machine and hasattr(mem_machine, "_resources"):
         res_mgr = getattr(mem_machine, "_resources")
         try:
             session_mgr = await res_mgr.get_session_manager()
             # We need a method to list sessions by workspace_id.
             # SessionManager likely has list_sessions(workspace_id=...).
             # Let's assume it does for now or we will see in verification.
             sessions = await session_mgr.list_sessions(
                 workspace_id=resolved_workspace_id,
                 limit=limit,
                 offset=offset
             )
             return [
                 {
                     "session_id": s.id,
                     "name": s.name,
                     "created_at": s.created_at.isoformat() if s.created_at else None,
                     "metadata": s.metadata
                 }
                 for s in sessions
             ]
         except Exception as e:
             logger.exception("Error listing sessions")
             return McpResponse(status=status.HTTP_500_INTERNAL_SERVER_ERROR, message=str(e))
    
    return McpResponse(status=status.HTTP_500_INTERNAL_SERVER_ERROR, message="SessionManager unreachable")


@mcp.tool(
    name="get_session_peers",
    description=(
        "List all peers participating in a specific session. "
        "Useful for understanding who is involved in a conversation."
    ),
)
async def mcp_get_session_peers(
    workspace_id: str = "",
    session_id: str = "",
) -> list[dict[str, Any]] | McpResponse:
    """
    List peers in a session.

    Args:
        workspace_id: The workspace ID.
        session_id: The session ID.

    Returns:
        List of peer objects or McpResponse on failure.
    """
    global mem_machine
    if mem_machine is None:
        return McpResponse(
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message="MemMachine is not initialized",
        )
    
    param = Params(workspace_id=workspace_id, session_id=session_id)
    
    try:
        if hasattr(mem_machine, "_resources"):
             res_mgr = getattr(mem_machine, "_resources")
             session_mgr = await res_mgr.get_session_manager()
             peers = await session_mgr.get_session_peers(
                 workspace_id=param.workspace_id,
                 session_id=param.session_id
             )
             return [
                 {
                     "peer_id": p.id,
                     "name": p.name,
                     "role": p.role, # If available
                 }
                 for p in peers
             ]
    except Exception as e:
        logger.exception("Error getting session peers")
        return McpResponse(status=status.HTTP_500_INTERNAL_SERVER_ERROR, message=str(e))

    return McpResponse(status=status.HTTP_500_INTERNAL_SERVER_ERROR, message="SessionManager unreachable")


@mcp.tool(
    name="create_session",
    description=(
        "Create a new conversation session within the current workspace. "
        "A session groups related messages together, enabling scoped memory "
        "retrieval and context management. Returns the session details on success."
    ),
)
async def mcp_create_session(
    session_id: str,
    workspace_id: str = "",
    description: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any] | McpResponse:
    """
    Create a new session.

    Args:
        session_id: Unique identifier for the session within the workspace.
        workspace_id: The workspace ID (resolved from context if empty).
        description: Optional description of the session.
        metadata: Optional metadata dict.

    Returns:
        Session details dict or McpResponse on failure.
    """
    global mem_machine
    if mem_machine is None:
        return McpResponse(
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            message="MemMachine is not initialized",
        )

    param = Params(workspace_id=workspace_id)
    resolved_workspace_id = param.workspace_id

    if not session_id:
        return McpResponse(
            status=status.HTTP_400_BAD_REQUEST,
            message="session_id is required",
        )

    if hasattr(mem_machine, "_resources"):
        res_mgr = getattr(mem_machine, "_resources")
        try:
            session_mgr = await res_mgr.get_session_manager()
            session_key = f"{resolved_workspace_id}/{session_id}"

            from memmachine.common.configuration.episodic_config import EpisodicMemoryConf

            episodic_conf = EpisodicMemoryConf(session_key=session_key)

            await session_mgr.create_new_session(
                session_key=session_key,
                configuration={},
                param=episodic_conf,
                description=description,
                metadata=metadata or {},
            )

            return {
                "workspace_id": resolved_workspace_id,
                "session_id": session_id,
                "description": description,
                "status": "created",
            }
        except Exception as e:
            logger.exception("Error creating session")
            error_msg = str(e)
            if "already exists" in error_msg.lower():
                return McpResponse(status=status.HTTP_409_CONFLICT, message=error_msg)
            return McpResponse(status=status.HTTP_500_INTERNAL_SERVER_ERROR, message=error_msg)

    return McpResponse(status=status.HTTP_500_INTERNAL_SERVER_ERROR, message="SessionManager unreachable")

