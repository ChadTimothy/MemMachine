"""Peer Manager implementation."""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timezone, timedelta
from typing import Any

import hashlib
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from memmachine.common.errors import ResourceNotFoundError, ResourceAlreadyExistsError
from memmachine.common.postgresql.models import Peer, ApiKey, PeerType, ApiKeyScope

logger = logging.getLogger(__name__)


def _hash_secret(secret: str) -> str:
    """Hash an API key secret using SHA-256."""
    return hashlib.sha256(secret.encode()).hexdigest()


def _verify_secret(secret: str, key_hash: str) -> bool:
    """Verify an API key secret against its hash."""
    return hashlib.sha256(secret.encode()).hexdigest() == key_hash


class PeerManager:
    """
    Manages Peer lifecycle and API keys.
    """

    def __init__(
        self,
        sql_engine: AsyncEngine,
    ) -> None:
        """Initialize the manager."""
        self._sql_engine = sql_engine
        self._session_factory = async_sessionmaker(
            self._sql_engine, expire_on_commit=False
        )

    def _create_session(self) -> AsyncSession:
        return self._session_factory()

    async def create_peer(
        self,
        workspace_id: str,
        peer_id: str,
        peer_type: PeerType = PeerType.AGENT,
        name: str | None = None,
        observe_me: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> Peer:
        """Create a new peer."""
        async with self._create_session() as session:
            # Check if exists
            stmt = select(Peer).where(
                Peer.workspace_id == workspace_id, Peer.peer_id == peer_id
            )
            result = await session.execute(stmt)
            if result.scalar_one_or_none():
                raise ResourceAlreadyExistsError(
                    f"Peer {peer_id} in workspace {workspace_id} already exists"
                )

            peer = Peer(
                workspace_id=workspace_id,
                peer_id=peer_id,
                type=peer_type,
                name=name,
                observe_me=observe_me,
                user_metadata=metadata or {},
            )
            session.add(peer)
            try:
                await session.commit()
            except IntegrityError as e:
                await session.rollback()
                # Could be FK violation on workspace_id
                raise ResourceNotFoundError(
                    f"Workspace {workspace_id} not found or other integrity error"
                ) from e
            
            await session.refresh(peer)
            
        logger.info(f"Created peer {peer_id} in workspace {workspace_id}")
        return peer

    async def delete_peer(self, workspace_id: str, peer_id: str) -> None:
        """Delete a peer."""
        async with self._create_session() as session:
            stmt = select(Peer).where(
                Peer.workspace_id == workspace_id, Peer.peer_id == peer_id
            )
            result = await session.execute(stmt)
            peer = result.scalar_one_or_none()
            
            if not peer:
                raise ResourceNotFoundError(f"Peer {peer_id} in workspace {workspace_id} not found")
            
            await session.delete(peer)
            await session.commit()

    async def get_peer(self, workspace_id: str, peer_id: str) -> Peer | None:
        """Get a peer by ID."""
        async with self._create_session() as session:
            stmt = select(Peer).where(
                Peer.workspace_id == workspace_id, Peer.peer_id == peer_id
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def list_peers(
        self,
        workspace_id: str,
        peer_type: PeerType | None = None,
    ) -> list[Peer]:
        """List peers in a workspace."""
        async with self._create_session() as session:
            stmt = select(Peer).where(Peer.workspace_id == workspace_id)
            if peer_type:
                stmt = stmt.where(Peer.type == peer_type)
            stmt = stmt.order_by(Peer.created_at.desc())
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def update_peer(
        self,
        workspace_id: str,
        peer_id: str,
        name: str | None = None,
        observe_me: bool | None = None,
        user_metadata: dict[str, Any] | None = None,
    ) -> Peer:
        """Update a peer."""
        async with self._create_session() as session:
            stmt = select(Peer).where(
                Peer.workspace_id == workspace_id, Peer.peer_id == peer_id
            )
            result = await session.execute(stmt)
            peer = result.scalar_one_or_none()

            if not peer:
                raise ResourceNotFoundError(
                    f"Peer {peer_id} in workspace {workspace_id} not found"
                )

            if name is not None:
                peer.name = name
            if observe_me is not None:
                peer.observe_me = observe_me
            if user_metadata is not None:
                peer.user_metadata = user_metadata

            await session.commit()
            await session.refresh(peer)
            return peer

    async def list_api_keys(
        self,
        workspace_id: str,
        peer_id: str | None = None,
        include_revoked: bool = False,
    ) -> list[ApiKey]:
        """
        List API keys for a workspace, optionally filtered by peer.

        Args:
            workspace_id: Workspace to list keys for.
            peer_id: Optional peer filter.
            include_revoked: If True, include revoked keys.

        Returns:
            List of ApiKey objects (key_hash is present but should
            never be exposed to callers).
        """
        async with self._create_session() as session:
            stmt = select(ApiKey).where(ApiKey.workspace_id == workspace_id)
            if peer_id is not None:
                stmt = stmt.where(ApiKey.peer_id == peer_id)
            if not include_revoked:
                stmt = stmt.where(ApiKey.revoked_at.is_(None))
            stmt = stmt.order_by(ApiKey.created_at.desc())
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def create_api_key(
        self,
        workspace_id: str,
        peer_id: str | None = None, # None = workspace admin
        name: str | None = None,
        scopes: list[ApiKeyScope] | None = None,
        expires_delta: timedelta | None = None,
    ) -> tuple[ApiKey, str]:
        """
        Create an API key.
        Returns tuple of (ApiKey object, plaintext_key_string).
        The plaintext_key_string is in the format 'key_id.secret' and should be
        returned to the user once.
        """
        key_id = secrets.token_urlsafe(16)
        secret = secrets.token_urlsafe(32)
        key_hash = _hash_secret(secret)
        
        expires_at = datetime.now(timezone.utc) + expires_delta if expires_delta else None

        async with self._create_session() as session:
            api_key = ApiKey(
                key_id=key_id,
                key_hash=key_hash,
                workspace_id=workspace_id,
                peer_id=peer_id,
                name=name,
                scopes=scopes or [ApiKeyScope.READ],
                expires_at=expires_at,
            )
            session.add(api_key)
            try:
                await session.commit()
            except IntegrityError as e:
                await session.rollback()
                raise ResourceNotFoundError(
                    f"Workspace {workspace_id} or Peer {peer_id} not found"
                ) from e
            
            await session.refresh(api_key)

        return api_key, f"{key_id}.{secret}"

    async def validate_api_key(self, api_key_str: str) -> ApiKey | None:
        """
        Validate an API key string (format: 'key_id.secret').
        Returns the ApiKey object if valid, None otherwise.
        """
        try:
            key_id, secret = api_key_str.split(".", 1)
        except ValueError:
            return None

        async with self._create_session() as session:
            stmt = select(ApiKey).where(ApiKey.key_id == key_id)
            result = await session.execute(stmt)
            api_key = result.scalar_one_or_none()

            if not api_key:
                return None
            
            # Check expiration / revocation
            now = datetime.now(timezone.utc)
            if api_key.revoked_at is not None:
                return None
            if api_key.expires_at is not None and api_key.expires_at < now:
                return None

            # Verify secret
            if not _verify_secret(secret, api_key.key_hash):
                return None
            
            # Update last_used_at (best effort, maybe async bg taask in future)
            # For now, synchronous-ish update
            stmt_update = (
                update(ApiKey)
                .where(ApiKey.key_id == key_id)
                .values(last_used_at=now)
            )
            await session.execute(stmt_update)
            await session.commit()
            
            return api_key

    async def revoke_api_key(self, workspace_id: str, key_id: str) -> None:
        """Revoke an API key by setting its revoked_at timestamp.

        Raises:
            ResourceNotFoundError: If the key does not exist or does not
                belong to the specified workspace.
        """
        async with self._create_session() as session:
            stmt = select(ApiKey).where(
                ApiKey.key_id == key_id,
                ApiKey.workspace_id == workspace_id,
            )
            result = await session.execute(stmt)
            api_key = result.scalar_one_or_none()
            if not api_key:
                raise ResourceNotFoundError(
                    f"API key {key_id} not found in workspace {workspace_id}"
                )
            api_key.revoked_at = datetime.now(timezone.utc)
            await session.commit()
            logger.info("Revoked API key %s in workspace %s", key_id, workspace_id)
