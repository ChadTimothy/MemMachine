"""Authentication middleware for MemMachine API.

Extracts Bearer tokens from the Authorization header, validates them
via PeerManager, and injects the resolved API key context into
request.state for downstream handlers.

PeerManager MUST be available on ``app.state.peer_manager`` — there is
no fallback.  The server will refuse to start without it.
"""

import logging

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from memmachine.peer.peer_manager import PeerManager

logger = logging.getLogger(__name__)

# Paths that do NOT require authentication.
PUBLIC_PATHS: set[str] = {
    "/api/v2/health",
    "/api/v2/metrics",
    "/api/v2/auth/keys/validate",
    "/docs",
    "/openapi.json",
    "/redoc",
}

# Prefixes that are always public (MCP has its own auth layer).
PUBLIC_PREFIXES: tuple[str, ...] = (
    "/mcp",
)


def _is_public(path: str) -> bool:
    """Return True if the request path is public."""
    if path in PUBLIC_PATHS:
        return True
    return any(path.startswith(prefix) for prefix in PUBLIC_PREFIXES)


class AuthMiddleware(BaseHTTPMiddleware):
    """Validate Bearer tokens and inject API key context into request.state.

    Every non-public request must carry a valid ``Authorization: Bearer
    <key_id>.<secret>`` header.  After validation the middleware sets:

    * ``request.state.api_key``   – the resolved ``ApiKey`` ORM object
    * ``request.state.workspace_id``
    * ``request.state.peer_id``
    * ``request.state.scopes``
    """

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        # Public endpoints are always allowed.
        if _is_public(request.url.path):
            return await call_next(request)

        # PeerManager is required — no fallback.
        peer_manager: PeerManager = request.app.state.peer_manager

        # --- Extract Bearer token ---
        auth_header: str | None = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return Response(
                content='{"detail":"Missing or malformed Authorization header"}',
                status_code=401,
                media_type="application/json",
            )

        token = auth_header[len("Bearer ") :]
        if not token or "." not in token:
            return Response(
                content='{"detail":"Invalid API key format"}',
                status_code=401,
                media_type="application/json",
            )

        # --- Validate token ---
        try:
            api_key = await peer_manager.validate_api_key(token)
        except Exception:
            logger.exception("Error validating API key")
            return Response(
                content='{"detail":"Authentication error"}',
                status_code=500,
                media_type="application/json",
            )

        if api_key is None:
            return Response(
                content='{"detail":"Invalid or expired API key"}',
                status_code=401,
                media_type="application/json",
            )

        # --- Inject context ---
        request.state.api_key = api_key
        request.state.workspace_id = api_key.workspace_id
        request.state.peer_id = api_key.peer_id
        request.state.scopes = api_key.scopes

        return await call_next(request)
