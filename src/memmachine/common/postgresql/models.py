"""Core SQLAlchemy models for Peer Architecture.

Includes Workspaces, Peers, API Keys, Sessions, and SessionPeers.
"""
from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, ENUM
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for core models."""


class PeerType(str, enum.Enum):
    """Type of peer."""

    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class ApiKeyScope(str, enum.Enum):
    """Scope for API keys."""

    READ = "read"
    WRITE = "write"
    ADMIN = "admin"


class Workspace(Base):
    """Workspace model."""

    __tablename__ = "workspaces"

    workspace_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict[str, Any]] = mapped_column(
        JSON, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    peers: Mapped[list["Peer"]] = relationship(back_populates="workspace")
    sessions: Mapped[list["Session"]] = relationship(back_populates="workspace")
    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="workspace")


class Peer(Base):
    """Peer model."""

    __tablename__ = "peers"

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.workspace_id", ondelete="CASCADE"), primary_key=True
    )
    peer_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    type: Mapped[PeerType] = mapped_column(
        ENUM(PeerType, name="peer_type", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        server_default="agent",
    )
    name: Mapped[str | None] = mapped_column(String(255))
    observe_me: Mapped[bool] = mapped_column(
        Boolean, server_default="true", nullable=False
    )
    user_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSON, server_default="{}", name="metadata"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    workspace: Mapped["Workspace"] = relationship(back_populates="peers")
    sessions: Mapped[list["SessionPeer"]] = relationship(back_populates="peer")


class ApiKey(Base):
    """API Key model."""

    __tablename__ = "api_keys"

    key_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    key_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.workspace_id", ondelete="CASCADE"), nullable=False
    )
    peer_id: Mapped[str | None] = mapped_column(String(255)) 
    # Composite FK manually simplified or handled at db level. 
    # SQLAlchemy composite FKs can be complex, for now relying on DB enforcement.
    
    scopes: Mapped[list[ApiKeyScope]] = mapped_column(
        ARRAY(ENUM(ApiKeyScope, name="api_key_scope", create_type=False,
                   values_callable=lambda e: [m.value for m in e])),
        nullable=False,
        server_default="{read}",
    )
    name: Mapped[str | None] = mapped_column(String(255))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    workspace: Mapped["Workspace"] = relationship(back_populates="api_keys")


class Session(Base):
    """Session model."""

    __tablename__ = "sessions"

    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.workspace_id", ondelete="CASCADE"), primary_key=True
    )
    session_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    description: Mapped[str | None] = mapped_column(Text)
    user_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSON, server_default="{}", name="metadata"
    )
    episode_count: Mapped[int] = mapped_column(
        Integer, server_default="0", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    workspace: Mapped["Workspace"] = relationship(back_populates="sessions")
    peers: Mapped[list["SessionPeer"]] = relationship(back_populates="session")


class SessionPeer(Base):
    """Session Peer link model."""

    __tablename__ = "session_peers"

    workspace_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    peer_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observe_me: Mapped[bool] = mapped_column(
        Boolean, server_default="true", nullable=False
    )
    observe_others: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    session: Mapped["Session"] = relationship(
        back_populates="peers",
        foreign_keys=[workspace_id, session_id],
        primaryjoin="and_(Session.workspace_id==SessionPeer.workspace_id, Session.session_id==SessionPeer.session_id)"
    )
    peer: Mapped["Peer"] = relationship(
        back_populates="sessions",
        foreign_keys=[workspace_id, peer_id],
        primaryjoin="and_(Peer.workspace_id==SessionPeer.workspace_id, Peer.peer_id==SessionPeer.peer_id)"
    )
    
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "session_id"],
            ["sessions.workspace_id", "sessions.session_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "peer_id"],
            ["peers.workspace_id", "peers.peer_id"],
            ondelete="CASCADE",
        ),
    )
