"""Workspace Manager implementation."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from memmachine.common.errors import ResourceNotFoundError, ResourceAlreadyExistsError
from memmachine.common.postgresql.models import Workspace
from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
    FalkorDBVectorGraphStoreParams,
)

logger = logging.getLogger(__name__)


def _workspace_graph_name(workspace_id: str) -> str:
    """Derive the FalkorDB graph name for a workspace."""
    # Sanitise to avoid invalid graph names
    safe = workspace_id.replace("-", "_")
    return f"ws_{safe}"


class WorkspaceManager:
    """
    Manages workspace lifecycle and FalkorDB graph provisioning.
    """

    def __init__(
        self,
        falkordb_params: FalkorDBVectorGraphStoreParams,
        sql_engine: AsyncEngine,
    ) -> None:
        """Initialize the manager."""
        self._falkordb_params = falkordb_params
        self._sql_engine = sql_engine
        self._session_factory = async_sessionmaker(
            self._sql_engine, expire_on_commit=False
        )
        self._falkor_client: Any = None

    def _create_session(self) -> AsyncSession:
        return self._session_factory()

    async def _ensure_falkor_connected(self) -> Any:
        """Lazily connect to FalkorDB and return the client."""
        if self._falkor_client is not None:
            return self._falkor_client

        from falkordb.asyncio import FalkorDB  # type: ignore[import-untyped]

        kwargs: dict[str, Any] = {
            "host": self._falkordb_params.host,
            "port": self._falkordb_params.port,
            "ssl": self._falkordb_params.ssl,
        }
        if self._falkordb_params.password:
            kwargs["password"] = self._falkordb_params.password

        self._falkor_client = FalkorDB(**kwargs)
        return self._falkor_client

    async def create_workspace(
        self,
        workspace_id: str,
        name: str,
        description: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> Workspace:
        """Create a new workspace with its FalkorDB graph."""
        async with self._create_session() as session:
            # Check if exists
            stmt = select(Workspace).where(Workspace.workspace_id == workspace_id)
            result = await session.execute(stmt)
            if result.scalar_one_or_none():
                raise ResourceAlreadyExistsError(
                    f"Workspace {workspace_id} already exists"
                )

            workspace = Workspace(
                workspace_id=workspace_id,
                name=name,
                description=description,
                config=config or {},
            )
            session.add(workspace)
            try:
                await session.commit()
            except IntegrityError as e:
                await session.rollback()
                raise ResourceAlreadyExistsError(
                    f"Workspace {workspace_id} already exists"
                ) from e

            await session.refresh(workspace)

        # Provision FalkorDB graph — touch it so it's created
        graph_name = _workspace_graph_name(workspace_id)
        client = await self._ensure_falkor_connected()
        graph = client.select_graph(graph_name)
        # Run a trivial query to force graph creation
        await graph.query("RETURN 1")

        logger.info("Created workspace %s (graph=%s)", workspace_id, graph_name)
        return workspace

    async def get_workspace(self, workspace_id: str) -> Workspace | None:
        """Get a workspace by ID."""
        async with self._create_session() as session:
            stmt = select(Workspace).where(Workspace.workspace_id == workspace_id)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def list_workspaces(self) -> list[Workspace]:
        """List all workspaces."""
        async with self._create_session() as session:
            stmt = select(Workspace).order_by(Workspace.created_at.desc())
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def delete_workspace(self, workspace_id: str) -> None:
        """Delete a workspace and its FalkorDB graph."""
        async with self._create_session() as session:
            stmt = select(Workspace).where(Workspace.workspace_id == workspace_id)
            result = await session.execute(stmt)
            if not result.scalar_one_or_none():
                raise ResourceNotFoundError(f"Workspace {workspace_id} not found")

            await session.execute(
                delete(Workspace).where(Workspace.workspace_id == workspace_id)
            )
            await session.commit()

        # Delete FalkorDB graph
        graph_name = _workspace_graph_name(workspace_id)
        client = await self._ensure_falkor_connected()
        graph = client.select_graph(graph_name)
        try:
            await graph.delete()
        except Exception:
            logger.warning(
                "FalkorDB graph %s deletion failed (may not exist)",
                graph_name,
                exc_info=True,
            )

        logger.info("Deleted workspace %s (graph=%s)", workspace_id, graph_name)
