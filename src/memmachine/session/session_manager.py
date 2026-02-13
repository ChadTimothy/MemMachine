import logging
import json
import os
from typing import Any, cast
from datetime import datetime, timezone

from sqlalchemy import select, update, insert, delete, and_, text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB

from memmachine.common.configuration.episodic_config import EpisodicMemoryConf
from memmachine.common.errors import SessionAlreadyExistsError, SessionNotFoundError
from memmachine.common.session_manager.session_data_manager import SessionDataManager
from memmachine.common.postgresql.models import Session, SessionPeer
# We need to define ShortTermMemory model since it wasn't in core models yet
# Or add it to models.py. Adding here for now to allow self-contained management.

logger = logging.getLogger(__name__)

class Base(DeclarativeBase):
    pass

class ShortTermMemory(Base):
    __tablename__ = "session_stm"
    
    workspace_id: Mapped[str] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(primary_key=True)
    summary: Mapped[str]
    last_seq: Mapped[int]
    episode_num: Mapped[int]
    timestamp: Mapped[int]
    
    # FKs would ideally point to sessions, but we don't want to redefine Session here.
    # We will rely on application logic or add FK constraint via DDL if needed.
    # For now, loose coupling.

class SessionManager(SessionDataManager):
    """
    SessionManager implementation using the Peer Architecture schema.
    Replaces legacy SessionDataManagerSQL.
    """

    def __init__(self, engine: AsyncEngine):
        self._engine = engine
        self._async_session = async_sessionmaker(bind=self._engine, expire_on_commit=False)

    async def close(self) -> None:
        pass

    async def create_tables(self) -> None:
        """Create STM table if needed. Core tables are managed by Alembic."""
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def drop_tables(self) -> None:
        """Drop STM table."""
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    def _parse_key(self, session_key: str) -> tuple[str, str]:
        """Parse session_key into (workspace_id, session_id)."""
        if "/" in session_key:
            parts = session_key.split("/", 1)
            return parts[0], parts[1]
        return "ws_legacy", session_key

    async def create_new_session(
        self,
        session_key: str,
        configuration: dict[str, object],
        param: EpisodicMemoryConf,
        description: str,
        metadata: dict[str, object],
    ) -> None:
        workspace_id, session_id = self._parse_key(session_key)
        
        # Serialize config and params into metadata for storage
        # New schema stores these in metadata or separate columns?
        # We will store in metadata under reserved keys to preserve interface.
        
        if hasattr(param, "model_dump"):
            param_data = param.model_dump(mode="json")
        elif hasattr(param, "dict"):
            param_data = param.dict()
        else:
            param_data = param.__dict__

        full_metadata = metadata.copy()
        full_metadata["_config"] = configuration
        full_metadata["_params"] = param_data

        async with self._async_session() as session:
            # Check existence
            stmt = select(Session).where(
                Session.workspace_id == workspace_id,
                Session.session_id == session_id
            )
            result = await session.execute(stmt)
            existing = result.scalars().first()
            if existing:
                raise SessionAlreadyExistsError(session_key)

            new_session = Session(
                workspace_id=workspace_id,
                session_id=session_id,
                description=description,
                user_metadata=full_metadata,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
            session.add(new_session)
            await session.commit()

    async def delete_session(self, session_key: str) -> None:
        workspace_id, session_id = self._parse_key(session_key)
        async with self._async_session() as session:
            stmt = select(Session).where(
                Session.workspace_id == workspace_id,
                Session.session_id == session_id
            )
            result = await session.execute(stmt)
            existing = result.scalars().first()
            if not existing:
                raise SessionNotFoundError(session_key)
            
            await session.delete(existing)
            
            # Also delete STM
            stm_stmt = delete(ShortTermMemory).where(
                 ShortTermMemory.workspace_id == workspace_id,
                 ShortTermMemory.session_id == session_id
            )
            await session.execute(stm_stmt)
            
            await session.commit()

    async def get_session_info(self, session_key: str) -> SessionDataManager.SessionInfo | None:
        workspace_id, session_id = self._parse_key(session_key)
        async with self._async_session() as session:
            stmt = select(Session).where(
                Session.workspace_id == workspace_id,
                Session.session_id == session_id
            )
            result = await session.execute(stmt)
            existing = result.scalars().first()
            
            if not existing:
                return None
            
            meta = existing.user_metadata or {}
            config = meta.get("_config", {})
            param_data = meta.get("_params", {})
            user_meta = {k: v for k, v in meta.items() if k not in ["_config", "_params"]}
            
            param = EpisodicMemoryConf(**param_data)
            
            return SessionDataManager.SessionInfo(
                configuration=config,
                description=existing.description or "",
                user_metadata=user_meta,
                episode_memory_conf=param
            )

    async def get_sessions(self, filters: dict[str, object] | None = None) -> list[str]:
        # Logic for JSON contains on 'metadata'
        stmt = select(Session)
        
        async with self._async_session() as session:
             # Basic implementation without deep JSON filtering for now, or use mapped implementation
             # If filters provided, query matching metadata
             if filters:
                 # Postgres specific JSONB contains
                 stmt = stmt.where(Session.user_metadata.contains(filters))
             
             result = await session.execute(stmt)
             rows = result.scalars().all()
             
             keys = []
             for row in rows:
                 if row.workspace_id == "ws_legacy":
                     keys.append(row.session_id)
                 else:
                     keys.append(f"{row.workspace_id}/{row.session_id}")
             return keys

    async def list_sessions(
        self,
        workspace_id: str,
        limit: int = 100,
        cursor: str | None = None,
    ) -> list[Session]:
        """List all sessions in a workspace."""
        async with self._async_session() as session:
            stmt = select(Session).where(Session.workspace_id == workspace_id)
            # Todo: implement pagination
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def get_session_peers(self, workspace_id: str, session_id: str) -> list[SessionPeer]:
        """Get peers in a session."""
        async with self._async_session() as session:
            stmt = select(SessionPeer).where(
                SessionPeer.workspace_id == workspace_id,
                SessionPeer.session_id == session_id
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def save_short_term_memory(
        self,
        session_key: str,
        summary: str,
        last_seq: int,
        episode_num: int,
    ) -> None:
        workspace_id, session_id = self._parse_key(session_key)
        async with self._async_session() as session:
            # Upsert logic
            stmt = select(ShortTermMemory).where(
                ShortTermMemory.workspace_id == workspace_id,
                ShortTermMemory.session_id == session_id
            )
            result = await session.execute(stmt)
            existing = result.scalars().first()
            
            if existing:
                existing.summary = summary
                existing.last_seq = last_seq
                existing.episode_num = episode_num
                existing.timestamp = int(os.times()[4])
            else:
                new_stm = ShortTermMemory(
                    workspace_id=workspace_id,
                    session_id=session_id,
                    summary=summary,
                    last_seq=last_seq,
                    episode_num=episode_num,
                    timestamp=int(os.times()[4])
                )
                session.add(new_stm)
            await session.commit()

    async def get_short_term_memory(self, session_key: str) -> tuple[str, int, int]:
        workspace_id, session_id = self._parse_key(session_key)
        async with self._async_session() as session:
            stmt = select(ShortTermMemory).where(
                ShortTermMemory.workspace_id == workspace_id,
                ShortTermMemory.session_id == session_id
            )
            result = await session.execute(stmt)
            stm = result.scalars().first()
            
            if not stm:
                 raise ValueError(f"session {session_key} does not have short term memory")
            
            return stm.summary, stm.episode_num, stm.last_seq

    async def update_session_episodic_config(
        self,
        session_key: str,
        enabled: bool | None = None,
        long_term_memory_enabled: bool | None = None,
        short_term_memory_enabled: bool | None = None,
    ) -> None:
        workspace_id, session_id = self._parse_key(session_key)
        async with self._async_session() as session:
            stmt = select(Session).where(
                Session.workspace_id == workspace_id,
                Session.session_id == session_id
            )
            result = await session.execute(stmt)
            existing = result.scalars().first()
            if not existing:
                raise SessionNotFoundError(session_key)
            
            # Mutable dict update
            meta = dict(existing.user_metadata or {})
            params = dict(meta.get("_params", {}))
            
            if enabled is not None:
                params["enabled"] = enabled
            if long_term_memory_enabled is not None:
                params["long_term_memory_enabled"] = long_term_memory_enabled
            if short_term_memory_enabled is not None:
                params["short_term_memory_enabled"] = short_term_memory_enabled
                
            meta["_params"] = params
            
            # Force update (SQLAlchemy tracks mutations on JSONB? sometimes tricky)
            # Assigning new dict works.
            existing.user_metadata = meta
            await session.commit()
