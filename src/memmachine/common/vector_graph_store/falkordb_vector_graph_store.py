"""
FalkorDB-based vector graph store implementation.

This module provides an asynchronous implementation
of a vector graph store using FalkorDB as the backend database.
"""

import asyncio
import logging
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import Enum
from typing import Any, cast
from uuid import uuid4

from pydantic import BaseModel, Field
import numpy as np

from memmachine.common.data_types import SimilarityMetric
from memmachine.common.filter.filter_parser import (
    And as FilterAnd,
)
from memmachine.common.filter.filter_parser import (
    Comparison as FilterComparison,
)
from memmachine.common.filter.filter_parser import (
    FilterExpr,
)
from memmachine.common.filter.filter_parser import (
    Or as FilterOr,
)

from .data_types import (
    Edge,
    EntityType,
    Node,
    OrderedPropertyValue,
    PropertyValue,
    demangle_embedding_name,
    demangle_property_name,
    is_mangled_embedding_name,
    is_mangled_property_name,
    mangle_embedding_name,
    mangle_property_name,
)
from .vector_graph_store import VectorGraphStore

logger = logging.getLogger(__name__)

# Sentinel for temporal property tracking.
_TEMPORAL_PROPERTIES_KEY = "_temporal_properties_"


class FalkorDBVectorGraphStoreParams(BaseModel):
    """Parameters for FalkorDBVectorGraphStore.

    Attributes:
        host: FalkorDB host.
        port: FalkorDB port.
        password: FalkorDB password (empty string for no auth).
        graph_name: Named graph within FalkorDB.
        ssl: Whether to use SSL.
        force_exact_similarity_search: Whether to force exact similarity search.
        range_index_creation_threshold: Entity count threshold for range indexes.
        vector_index_creation_threshold: Entity count threshold for vector indexes.

    """

    host: str = Field(default="localhost", description="FalkorDB host")
    port: int = Field(default=6379, description="FalkorDB port")
    password: str = Field(default="", description="FalkorDB password")
    graph_name: str = Field(default="memmachine", description="FalkorDB graph name")
    ssl: bool = Field(default=False, description="Use SSL")
    force_exact_similarity_search: bool = Field(
        False,
        description="Whether to force exact similarity search",
    )
    range_index_creation_threshold: int = Field(
        10_000,
        description="Entity count threshold for range indexes",
    )
    vector_index_creation_threshold: int = Field(
        10_000,
        description="Entity count threshold for vector indexes",
    )


class FalkorDBVectorGraphStore(VectorGraphStore):
    """Asynchronous FalkorDB-based implementation of VectorGraphStore."""

    class CacheIndexState(Enum):
        """Index state cached locally."""

        CREATING = 0
        ONLINE = 1

    def __init__(self, params: FalkorDBVectorGraphStoreParams) -> None:
        """Initialize the graph store with the provided parameters."""
        super().__init__()

        self._host = params.host
        self._port = params.port
        self._password = params.password
        self._graph_name = params.graph_name
        self._ssl = params.ssl

        self._force_exact_similarity_search = params.force_exact_similarity_search
        self._range_index_creation_threshold = params.range_index_creation_threshold
        self._vector_index_creation_threshold = params.vector_index_creation_threshold

        self._graph: Any = None
        self._client: Any = None
        self._connected = False

        self._index_state_cache: dict[str, FalkorDBVectorGraphStore.CacheIndexState] = {}
        self._populate_index_state_cache_lock = asyncio.Lock()

        self._collection_node_counts: dict[str, int] = {}
        self._relation_edge_counts: dict[str, int] = {}

        self._background_tasks: set[asyncio.Task] = set()  # type: ignore[type-arg]

    async def _ensure_connected(self) -> None:
        """Lazily import and connect to FalkorDB."""
        if self._connected:
            return

        from falkordb.asyncio import FalkorDB  # type: ignore[import-untyped]

        kwargs: dict[str, Any] = {
            "host": self._host,
            "port": self._port,
            "ssl": self._ssl,
        }
        if self._password:
            kwargs["password"] = self._password

        self._client = FalkorDB(**kwargs)
        self._graph = self._client.select_graph(self._graph_name)
        self._connected = True

    def _track_task(self, task: asyncio.Task) -> None:  # type: ignore[type-arg]
        """Keep background tasks from being garbage collected prematurely."""
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    # ------------------------------------------------------------------
    # Core CRUD
    # ------------------------------------------------------------------

    async def add_nodes(
        self,
        *,
        collection: str,
        nodes: Iterable[Node],
    ) -> None:
        """Add nodes to a collection, creating indexes as needed."""
        await self._ensure_connected()

        if collection not in self._collection_node_counts:
            self._collection_node_counts[collection] = await self._count_nodes(
                collection,
            )

        sanitized_collection = _sanitize_name(collection)
        sanitized_embedding_names: set[str] = set()
        embedding_dimensions_by_name: dict[str, int] = {}
        embedding_similarity_by_name: dict[str, SimilarityMetric] = {}

        query_nodes = []
        for node in nodes:
            query_node_properties = _sanitize_properties(
                {
                    mangle_property_name(key): value
                    for key, value in node.properties.items()
                },
            )

            for embedding_name, (
                embedding,
                similarity_metric,
            ) in node.embeddings.items():
                sanitized_embedding_name = _sanitize_name(
                    mangle_embedding_name(embedding_name),
                )
                sanitized_similarity_metric_name = _sanitize_name(
                    _similarity_metric_property_name(embedding_name),
                )

                sanitized_embedding_names.add(sanitized_embedding_name)
                embedding_dimensions_by_name[sanitized_embedding_name] = len(embedding)
                embedding_similarity_by_name[sanitized_embedding_name] = (
                    similarity_metric
                )

                query_node_properties[sanitized_embedding_name] = embedding
                query_node_properties[sanitized_similarity_metric_name] = (
                    similarity_metric.value
                )

            query_nodes.append(
                {
                    "uid": str(node.uid),
                    "properties": query_node_properties,
                }
            )

        if not query_nodes:
            return

        # FalkorDB doesn't support nested dict params in UNWIND well,
        # so we issue one CREATE per node.
        for qn in query_nodes:
            flat_params, set_clauses = _flatten_entity_properties("n", qn["properties"])
            flat_params["uid"] = qn["uid"]

            # Explicitly set uid via SET clause
            set_clauses.insert(0, "n.uid = $uid")

            set_part = ", ".join(set_clauses)
            query = (
                f"CREATE (n:{sanitized_collection})\n"
                f"SET {set_part}"
            )
            await self._graph.query(query, flat_params)

        self._collection_node_counts[collection] += len(query_nodes)

        if (
            self._collection_node_counts[collection]
            >= self._range_index_creation_threshold
        ):
            self._track_task(
                asyncio.create_task(
                    self._create_initial_indexes_if_not_exist(
                        EntityType.NODE,
                        sanitized_collection,
                    ),
                )
            )

        if (
            self._collection_node_counts[collection]
            >= self._vector_index_creation_threshold
        ):
            for sanitized_embedding_name in sanitized_embedding_names:
                idx_name = _index_name(
                    EntityType.NODE,
                    sanitized_collection,
                    sanitized_embedding_name,
                )
                if idx_name not in self._index_state_cache:
                    self._track_task(
                        asyncio.create_task(
                            self._create_vector_index_if_not_exists(
                                entity_type=EntityType.NODE,
                                sanitized_collection_or_relation=sanitized_collection,
                                sanitized_embedding_name=sanitized_embedding_name,
                                dimensions=embedding_dimensions_by_name[
                                    sanitized_embedding_name
                                ],
                                similarity_metric=embedding_similarity_by_name[
                                    sanitized_embedding_name
                                ],
                            ),
                        )
                    )

    async def add_edges(
        self,
        *,
        relation: str,
        source_collection: str,
        target_collection: str,
        edges: Iterable[Edge],
    ) -> None:
        """Add edges between collections, creating indexes as needed."""
        await self._ensure_connected()

        if relation not in self._relation_edge_counts:
            self._relation_edge_counts[relation] = await self._count_edges(relation)

        sanitized_relation = _sanitize_name(relation)
        sanitized_embedding_names: set[str] = set()
        embedding_dimensions_by_name: dict[str, int] = {}
        embedding_similarity_by_name: dict[str, SimilarityMetric] = {}

        query_edges = []
        for edge in edges:
            query_edge_properties = _sanitize_properties(
                {
                    mangle_property_name(key): value
                    for key, value in edge.properties.items()
                },
            )

            for embedding_name, (
                embedding,
                similarity_metric,
            ) in edge.embeddings.items():
                sanitized_embedding_name = _sanitize_name(
                    mangle_embedding_name(embedding_name),
                )
                sanitized_similarity_metric_name = _sanitize_name(
                    _similarity_metric_property_name(embedding_name),
                )

                sanitized_embedding_names.add(sanitized_embedding_name)
                embedding_dimensions_by_name[sanitized_embedding_name] = len(embedding)
                embedding_similarity_by_name[sanitized_embedding_name] = (
                    similarity_metric
                )

                query_edge_properties[sanitized_embedding_name] = embedding
                query_edge_properties[sanitized_similarity_metric_name] = (
                    similarity_metric.value
                )

            query_edges.append(
                {
                    "uid": str(edge.uid),
                    "source_uid": str(edge.source_uid),
                    "target_uid": str(edge.target_uid),
                    "properties": query_edge_properties,
                }
            )

        if not query_edges:
            return

        sanitized_source_collection = _sanitize_name(source_collection)
        sanitized_target_collection = _sanitize_name(target_collection)

        for qe in query_edges:
            flat_params, set_clauses = _flatten_entity_properties("r", qe["properties"])
            flat_params["edge_uid"] = qe["uid"]
            flat_params["source_uid"] = qe["source_uid"]
            flat_params["target_uid"] = qe["target_uid"]

            set_part = ", ".join(set_clauses)
            query = (
                "MATCH"
                f" (source:{sanitized_source_collection} {{uid: $source_uid}}),"
                f" (target:{sanitized_target_collection} {{uid: $target_uid}})\n"
                f"CREATE (source)-[r:{sanitized_relation} {{uid: $edge_uid}}]->(target)\n"
                + (f"SET {set_part}" if set_part else "")
            )
            await self._graph.query(query, flat_params)

        self._relation_edge_counts[relation] += len(query_edges)

        if (
            self._relation_edge_counts[relation]
            >= self._range_index_creation_threshold
        ):
            self._track_task(
                asyncio.create_task(
                    self._create_initial_indexes_if_not_exist(
                        EntityType.EDGE,
                        sanitized_relation,
                    ),
                )
            )

        if (
            self._relation_edge_counts[relation]
            >= self._vector_index_creation_threshold
        ):
            for sanitized_embedding_name in sanitized_embedding_names:
                idx_name = _index_name(
                    EntityType.EDGE,
                    sanitized_relation,
                    sanitized_embedding_name,
                )
                if idx_name not in self._index_state_cache:
                    self._track_task(
                        asyncio.create_task(
                            self._create_vector_index_if_not_exists(
                                entity_type=EntityType.EDGE,
                                sanitized_collection_or_relation=sanitized_relation,
                                sanitized_embedding_name=sanitized_embedding_name,
                                dimensions=embedding_dimensions_by_name[
                                    sanitized_embedding_name
                                ],
                                similarity_metric=embedding_similarity_by_name[
                                    sanitized_embedding_name
                                ],
                            ),
                        )
                    )

    async def get_nodes(
        self,
        *,
        collection: str,
        node_uids: Iterable[str],
    ) -> list[Node]:
        """Retrieve nodes by uid from a specific collection."""
        await self._ensure_connected()

        sanitized_collection = _sanitize_name(collection)
        uid_list = [str(uid) for uid in node_uids]

        if not uid_list:
            return []

        # FalkorDB doesn't support UNWIND with param lists well,
        # so we query one at a time for reliability.
        all_nodes: list[Node] = []
        for uid in uid_list:
            result = await self._graph.query(
                f"MATCH (n:{sanitized_collection} {{uid: $uid}})\nRETURN n",
                {"uid": uid},
            )
            all_nodes.extend(_nodes_from_result(result))

        return all_nodes

    async def delete_nodes(
        self,
        *,
        collection: str,
        node_uids: Iterable[str],
    ) -> None:
        """Delete nodes by uid from a collection."""
        await self._ensure_connected()

        sanitized_collection = _sanitize_name(collection)
        uid_list = [str(uid) for uid in node_uids]

        for uid in uid_list:
            await self._graph.query(
                f"MATCH (n:{sanitized_collection} {{uid: $uid}})\nDETACH DELETE n",
                {"uid": uid},
            )

    async def update_node_properties(
        self,
        *,
        collection: str,
        node_uid: str,
        properties: dict[str, Any],
    ) -> None:
        """Update properties of a node."""
        await self._ensure_connected()

        sanitized_collection = _sanitize_name(collection)
        
        sanitized_props = _sanitize_properties(
            {
                mangle_property_name(key): value
                for key, value in properties.items()
            }
        )

        flat_params, set_clauses = _flatten_entity_properties("n", sanitized_props)
        flat_params["uid"] = str(node_uid)
        
        if not set_clauses:
             return

        set_part = ", ".join(set_clauses)
        query = (
            f"MATCH (n:{sanitized_collection} {{uid: $uid}})\n"
            f"SET {set_part}"
        )
        await self._graph.query(query, flat_params)

    async def execute_query(self, query: str, params: dict[str, Any] | None = None) -> Any:
        """Execute a raw Cypher query."""
        await self._ensure_connected()
        return await self._graph.query(query, params)

    async def delete_all_data(self) -> None:
        """Delete all data from the vector graph store."""
        await self._ensure_connected()
        try:
            await self._graph.delete()
        except Exception:
            logger.debug("graph.delete() failed, falling back to MATCH DELETE")
            await self._graph.query("MATCH (n) DETACH DELETE n")
        # Reinitialize graph reference after delete.
        self._graph = self._client.select_graph(self._graph_name)
        self._index_state_cache.clear()
        self._collection_node_counts.clear()
        self._relation_edge_counts.clear()

    async def validate_connection(self) -> bool:
        """Validate connectivity by running a simple query.

        Returns:
            True if the connection is valid.

        Raises:
            Exception: If the connection fails.

        """
        await self._ensure_connected()
        result = await self._graph.query("RETURN 1 AS ok")
        return bool(result.result_set and result.result_set[0][0] == 1)

    async def close(self) -> None:
        """Shut down and release resources."""
        if self._client is not None:
            try:
                await self._client.close()
            except Exception:
                logger.debug("Error closing FalkorDB client", exc_info=True)
        self._connected = False
        self._graph = None
        self._client = None

    # ------------------------------------------------------------------
    # Search methods
    # ------------------------------------------------------------------

    async def search_matching_nodes(
        self,
        *,
        collection: str,
        limit: int | None = None,
        offset: int | None = None,
        property_filter: FilterExpr | None = None,
    ) -> list[Node]:
        """Search nodes that match the provided property filters."""
        await self._ensure_connected()

        sanitized_collection = _sanitize_name(collection)

        query_filter_string, query_filter_params = _build_query_filter(
            "n", property_filter,
        )

        query = (
            f"MATCH (n:{sanitized_collection})\n"
            f"WHERE {query_filter_string}\n"
            "RETURN n\n"
            + (f"SKIP {offset}\n" if offset is not None else "")
            + (f"LIMIT {limit}" if limit is not None else "")
        )
        result = await self._graph.query(query, query_filter_params)
        return _nodes_from_result(result)

    async def search_related_nodes(
        self,
        *,
        relation: str,
        other_collection: str,
        this_collection: str,
        this_node_uid: str,
        find_sources: bool = True,
        find_targets: bool = True,
        limit: int | None = None,
        edge_property_filter: FilterExpr | None = None,
        node_property_filter: FilterExpr | None = None,
    ) -> list[Node]:
        """Search nodes connected by a relation with optional property filters."""
        await self._ensure_connected()

        if not (find_sources or find_targets):
            return []

        edge_filter_string, edge_filter_params = _build_query_filter(
            "r", edge_property_filter,
        )
        node_filter_string, node_filter_params = _build_query_filter(
            "n", node_property_filter,
        )

        sanitized_this_collection = _sanitize_name(this_collection)
        sanitized_other_collection = _sanitize_name(other_collection)
        sanitized_relation = _sanitize_name(relation)

        left_arrow = "-" if find_targets else "<-"
        right_arrow = "-" if find_sources else "->"

        all_params = {"node_uid": str(this_node_uid)}
        all_params.update(edge_filter_params)
        all_params.update(node_filter_params)

        query = (
            "MATCH"
            f" (m:{sanitized_this_collection} {{uid: $node_uid}})"
            f"{left_arrow}[r:{sanitized_relation}]{right_arrow}"
            f"(n:{sanitized_other_collection})\n"
            f"WHERE {edge_filter_string}\n"
            f"AND {node_filter_string}\n"
            "RETURN DISTINCT n\n"
            + (f"LIMIT {limit}" if limit is not None else "")
        )
        result = await self._graph.query(query, all_params)
        return _nodes_from_result(result)

    async def search_directional_nodes(
        self,
        *,
        collection: str,
        by_properties: Iterable[str],
        starting_at: Iterable[OrderedPropertyValue | None],
        order_ascending: Iterable[bool],
        include_equal_start: bool = False,
        limit: int | None = 1,
        property_filter: FilterExpr | None = None,
    ) -> list[Node]:
        """Find nodes ordered by property values in a chosen direction."""
        await self._ensure_connected()

        by_properties_list = list(by_properties)
        starting_at_list = list(starting_at)
        order_ascending_list = list(order_ascending)

        if not (
            len(by_properties_list) == len(starting_at_list) == len(order_ascending_list) > 0
        ):
            raise ValueError(
                "Lengths of by_properties, starting_at, and order_ascending "
                "must be equal and greater than 0.",
            )

        sanitized_collection = _sanitize_name(collection)
        sanitized_by_properties = [
            _sanitize_name(mangle_property_name(bp)) for bp in by_properties_list
        ]

        # Build params for starting_at values.
        starting_at_params: dict[str, Any] = {}
        for i, val in enumerate(starting_at_list):
            if val is not None:
                if isinstance(val, datetime):
                    starting_at_params[f"starting_at_{i}"] = val.timestamp()
                else:
                    starting_at_params[f"starting_at_{i}"] = val

        query_relational_requirements = _query_lexicographic_relational_requirements(
            "n",
            sanitized_by_properties,
            starting_at_list,
            order_ascending_list,
        )

        if include_equal_start:
            equal_parts = []
            for i, sp in enumerate(sanitized_by_properties):
                if starting_at_list[i] is not None:
                    equal_parts.append(f"n.{sp} = $starting_at_{i}")
                else:
                    equal_parts.append(f"n.{sp} IS NOT NULL")
            query_relational_requirements += " OR (" + " AND ".join(equal_parts) + ")"

        query_filter_string, query_filter_params = _build_query_filter(
            "n", property_filter,
        )

        query_order_by = "ORDER BY " + ", ".join(
            f"n.{sp} {'ASC' if order_ascending_list[i] else 'DESC'}"
            for i, sp in enumerate(sanitized_by_properties)
        ) + "\n"

        all_params = {**starting_at_params, **query_filter_params}

        query = (
            f"MATCH (n:{sanitized_collection})\n"
            f"WHERE ({query_relational_requirements})\n"
            f"AND {query_filter_string}\n"
            "RETURN n\n"
            f"{query_order_by}"
            + (f"LIMIT {limit}" if limit is not None else "")
        )
        result = await self._graph.query(query, all_params)
        return _nodes_from_result(result)

    async def search_similar_nodes(
        self,
        *,
        collection: str,
        embedding_name: str,
        query_embedding: list[float],
        similarity_metric: SimilarityMetric = SimilarityMetric.COSINE,
        limit: int | None = 100,
        offset: int | None = None,
        property_filter: FilterExpr | None = None,
        min_similarity: float | None = None,
    ) -> list[Node]:
        """Search nodes by vector similarity with optional property filters."""
        await self._ensure_connected()

        sanitized_collection = _sanitize_name(collection)
        sanitized_embedding_name = _sanitize_name(
            mangle_embedding_name(embedding_name),
        )
        vector_index_name = _index_name(
            EntityType.NODE,
            sanitized_collection,
            sanitized_embedding_name,
        )

        query_filter_string, query_filter_params = _build_query_filter(
            "n", property_filter,
        )

        # FalkorDB always uses indexed vector search (no exact fallback).
        # If there's no index, we fall back to a brute-force approach.
        do_indexed_search = not self._force_exact_similarity_search
        if do_indexed_search:
            await self._populate_index_state_cache()
            if (
                self._index_state_cache.get(vector_index_name)
                != FalkorDBVectorGraphStore.CacheIndexState.ONLINE
            ):
                do_indexed_search = False

        if do_indexed_search:
            if limit is None:
                limit = 1000

            query_limit = limit if property_filter is None else limit * 4
            if offset:
                query_limit += offset
                
            all_params: dict[str, Any] = {
                "query_embedding": query_embedding,
                "query_limit": query_limit,
            }
            all_params.update(query_filter_params)
            
            # Construct where clause which combines property filter and min_similarity
            where_clauses = []
            if property_filter is not None:
                where_clauses.append(query_filter_string)
            if min_similarity is not None:
                where_clauses.append(f"similarity >= {min_similarity}")
            
            where_part = ""
            if where_clauses:
                where_part = "WHERE " + " AND ".join(where_clauses) + "\n"

            query = (
                "CALL db.idx.vector.queryNodes("
                f"'{sanitized_collection}', '{sanitized_embedding_name}',"
                " $query_limit, vecf32($query_embedding))\n"
                "YIELD entity AS n, score AS similarity\n"
                "WITH n, similarity\n"
                f"{where_part}"
                "RETURN n\n"
                "ORDER BY similarity DESC\n"
                + (f"SKIP {offset}\n" if offset is not None else "")
                + f"LIMIT {limit}"
            )
            result = await self._graph.query(query, all_params)
            return _nodes_from_result(result)

        # Brute-force fallback: retrieve candidates and sort client-side.
        all_params = dict(query_filter_params)
        query = (
            f"MATCH (n:{sanitized_collection})\n"
            f"WHERE n.{sanitized_embedding_name} IS NOT NULL\n"
            f"AND {query_filter_string}\n"
            "RETURN n\n"
        )
        result = await self._graph.query(query, all_params)
        nodes = _nodes_from_result(result)

        return _rank_nodes_by_similarity(
            nodes, embedding_name, query_embedding, similarity_metric, limit, min_similarity,
        )

    # ------------------------------------------------------------------
    # Internal: counting
    # ------------------------------------------------------------------

    async def _count_nodes(self, collection: str) -> int:
        """Count the number of nodes in a collection."""
        sanitized_collection = _sanitize_name(collection)
        result = await self._graph.query(
            f"MATCH (n:{sanitized_collection})\nRETURN count(n) AS node_count"
        )
        if result.result_set:
            return result.result_set[0][0]
        return 0

    async def _count_edges(self, relation: str) -> int:
        """Count the number of edges having a relation type."""
        sanitized_relation = _sanitize_name(relation)
        result = await self._graph.query(
            f"MATCH ()-[r:{sanitized_relation}]->()\n"
            "RETURN count(r) AS relationship_count"
        )
        if result.result_set:
            return result.result_set[0][0]
        return 0

    # ------------------------------------------------------------------
    # Internal: indexing
    # ------------------------------------------------------------------

    async def _populate_index_state_cache(self) -> None:
        """Populate the index state cache from FalkorDB."""
        if self._index_state_cache:
            return

        async with self._populate_index_state_cache_lock:
            if not self._index_state_cache:
                try:
                    result = await self._graph.query(
                        "CALL db.indexes() YIELD label, properties, types, language, stopwords, entitytype"
                    )
                    for row in result.result_set:
                        label = row[0]
                        props = row[1]
                        idx_types = row[2]
                        if isinstance(props, list) and len(props) == 1:
                            prop_name = props[0]
                            if "VECTOR" in (idx_types if isinstance(idx_types, list) else [idx_types]):
                                idx_name = _index_name(
                                    EntityType.NODE, _sanitize_name(label), _sanitize_name(prop_name)
                                )
                                self._index_state_cache[idx_name] = (
                                    FalkorDBVectorGraphStore.CacheIndexState.ONLINE
                                )
                except Exception:
                    logger.debug("Failed to populate index cache", exc_info=True)

    async def _create_initial_indexes_if_not_exist(
        self,
        entity_type: EntityType,
        sanitized_collection_or_relation: str,
    ) -> None:
        """Create initial range indexes if missing."""
        await self._create_range_index_if_not_exists(
            entity_type=entity_type,
            sanitized_collection_or_relation=sanitized_collection_or_relation,
            sanitized_property_names="uid",
        )

    async def _create_range_index_if_not_exists(
        self,
        entity_type: EntityType,
        sanitized_collection_or_relation: str,
        sanitized_property_names: str | Iterable[str],
    ) -> None:
        """Create a range index if missing."""
        if isinstance(sanitized_property_names, str):
            sanitized_property_names = [sanitized_property_names]

        sanitized_property_names = list(sanitized_property_names)
        if len(sanitized_property_names) == 0:
            raise ValueError("sanitized_property_names must be nonempty")

        idx_name = _index_name(
            entity_type, sanitized_collection_or_relation, sanitized_property_names,
        )

        if idx_name in self._index_state_cache:
            return

        self._index_state_cache[idx_name] = (
            FalkorDBVectorGraphStore.CacheIndexState.CREATING
        )

        try:
            if entity_type == EntityType.NODE:
                for prop in sanitized_property_names:
                    query = (
                        f"CREATE INDEX FOR (n:{sanitized_collection_or_relation})"
                        f" ON (n.{prop})"
                    )
                    await self._graph.query(query)
            # FalkorDB doesn't support relationship indexes in the same way,
            # so we skip edge range indexes.
        except Exception:
            logger.debug("Range index creation failed (may already exist)", exc_info=True)

        self._index_state_cache[idx_name] = (
            FalkorDBVectorGraphStore.CacheIndexState.ONLINE
        )

    async def _create_vector_index_if_not_exists(
        self,
        entity_type: EntityType,
        sanitized_collection_or_relation: str,
        sanitized_embedding_name: str,
        dimensions: int,
        similarity_metric: SimilarityMetric = SimilarityMetric.COSINE,
    ) -> None:
        """Create a vector index if missing."""
        if not (1 <= dimensions <= 4096):
            raise ValueError("dimensions must be between 1 and 4096")

        idx_name = _index_name(
            entity_type,
            sanitized_collection_or_relation,
            sanitized_embedding_name,
        )

        if idx_name in self._index_state_cache:
            return

        self._index_state_cache[idx_name] = (
            FalkorDBVectorGraphStore.CacheIndexState.CREATING
        )

        match similarity_metric:
            case SimilarityMetric.COSINE:
                similarity_function = "cosine"
            case SimilarityMetric.EUCLIDEAN:
                similarity_function = "euclidean"
            case _:
                similarity_function = "cosine"

        try:
            if entity_type == EntityType.NODE:
                query = (
                    f"CREATE VECTOR INDEX FOR (n:{sanitized_collection_or_relation})"
                    f" ON (n.{sanitized_embedding_name})"
                    f" OPTIONS {{dimension: {dimensions},"
                    f" similarityFunction: '{similarity_function}'}}"
                )
                await self._graph.query(query)
        except Exception:
            logger.debug(
                "Vector index creation failed (may already exist)", exc_info=True
            )

        self._index_state_cache[idx_name] = (
            FalkorDBVectorGraphStore.CacheIndexState.ONLINE
        )


# ------------------------------------------------------------------
# Module-level utility functions (pure, no DB access)
# ------------------------------------------------------------------

def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    mag_a = sum(x * x for x in a) ** 0.5
    mag_b = sum(x * x for x in b) ** 0.5
    if mag_a == 0 or mag_b == 0:
        return 0.0
    return dot / (mag_a * mag_b)


def _euclidean_similarity(a: list[float], b: list[float]) -> float:
    """Compute Euclidean similarity (inverse of distance) between two vectors."""
    dist = sum((x - y) ** 2 for x, y in zip(a, b, strict=False)) ** 0.5
    return 1.0 / (1.0 + dist)


def _rank_nodes_by_similarity(
    nodes: list[Node],
    embedding_name: str,
    query_embedding: list[float],
    similarity_metric: SimilarityMetric,
    limit: int | None,
    min_similarity: float | None = None,
) -> list[Node]:
    """Rank nodes by client-side similarity computation."""
    sim_fn = (
        _cosine_similarity
        if similarity_metric == SimilarityMetric.COSINE
        else _euclidean_similarity
    )

    scored: list[tuple[float, Node]] = []
    for node in nodes:
        emb_data = node.embeddings.get(embedding_name)
        if emb_data is not None:
            score = sim_fn(emb_data[0], query_embedding)
            if min_similarity is not None and score < min_similarity:
                continue
            scored.append((score, node))

    scored.sort(key=lambda x: x[0], reverse=True)
    if limit is not None:
        scored = scored[:limit]

    return [node for _, node in scored]


def _flatten_entity_properties(
    entity_alias: str,
    properties: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Flatten sanitized properties into flat params + SET clauses for Cypher.

    Returns:
        A tuple of (flat_params, set_clauses).

    """
    flat_params: dict[str, Any] = {}
    set_clauses: list[str] = []
    temporal_props: list[str] = []

    for prop_name, prop_value in properties.items():
        if isinstance(prop_value, np.ndarray):
            prop_value = prop_value.tolist()

        param_key = f"p_{prop_name}"
        if isinstance(prop_value, datetime):
            flat_params[param_key] = prop_value.timestamp()
            temporal_props.append(prop_name)
        elif isinstance(prop_value, list) and prop_value and isinstance(prop_value[0], float):
            flat_params[param_key] = prop_value
            set_clauses.append(f"{entity_alias}.{prop_name} = vecf32(${param_key})")
            continue
        else:
            flat_params[param_key] = prop_value
        set_clauses.append(f"{entity_alias}.{prop_name} = ${param_key}")

    if temporal_props:
        flat_params["temporal_props"] = temporal_props
        set_clauses.append(f"{entity_alias}.{_TEMPORAL_PROPERTIES_KEY} = $temporal_props")

    return flat_params, set_clauses


_SANITIZE_NAME_PREFIX = "s_"


def _sanitize_name(name: str) -> str:
    """Sanitize a name for safe Cypher identifiers."""
    return _SANITIZE_NAME_PREFIX + "".join(
        c if c.isalnum() else f"_u{ord(c):x}_" for c in name
    )


def _desanitize_name(sanitized_name: str) -> str:
    """Restore a sanitized name to its original form."""
    return re.sub(
        r"_u([0-9a-fA-F]+)_",
        lambda match: chr(int(match[1], 16)),
        sanitized_name.removeprefix(_SANITIZE_NAME_PREFIX),
    )


def _sanitize_properties(
    properties: dict[str, PropertyValue] | None,
) -> dict[str, Any]:
    """Sanitize property names and convert datetimes to epoch floats."""
    if properties is None:
        return {}

    result: dict[str, Any] = {}
    for key, value in properties.items():
        sanitized_key = _sanitize_name(key)
        if isinstance(value, datetime):
            result[sanitized_key] = value.timestamp()
        elif isinstance(value, list):
            result[sanitized_key] = [
                v.timestamp() if isinstance(v, datetime) else v for v in value
            ]
        else:
            result[sanitized_key] = value
    return result


def _similarity_metric_property_name(embedding_name: str) -> str:
    """Get the similarity metric property name for an embedding."""
    return f"similarity_metric_for_{embedding_name}"


def _index_name(
    entity_type: EntityType,
    sanitized_collection_or_relation: str,
    sanitized_property_names: str | Iterable[str],
) -> str:
    """Generate a unique index name from entity type and properties."""
    if isinstance(sanitized_property_names, str):
        sanitized_property_names = [sanitized_property_names]

    sanitized_property_names_string = "_and_".join(
        f"{len(sanitized_property_name)}_{sanitized_property_name}"
        for sanitized_property_name in sanitized_property_names
    )

    return (
        f"{entity_type.value}_index"
        "_for_"
        f"{len(sanitized_collection_or_relation)}_"
        f"{sanitized_collection_or_relation}"
        "_on_"
        f"{sanitized_property_names_string}"
    )


def _nodes_from_result(result: object) -> list[Node]:
    """Parse FalkorDB query result into Node objects."""
    nodes: list[Node] = []
    if not result.result_set:
        return nodes

    for row in result.result_set:
        falkor_node = row[0]
        node_properties: dict[str, PropertyValue] = {}
        node_embeddings: dict[str, tuple[list[float], SimilarityMetric]] = {}

        # FalkorDB Node objects expose .properties as a dict.
        raw_props: dict[str, Any] = falkor_node.properties
        uid = raw_props.get("uid", "")

        # Determine which properties are temporal.
        temporal_props_list: list[str] = raw_props.get(_TEMPORAL_PROPERTIES_KEY, []) or []
        temporal_props_set = set(temporal_props_list)

        for raw_name, raw_value in raw_props.items():
            if raw_name == "uid" or raw_name == _TEMPORAL_PROPERTIES_KEY:
                continue

            desanitized_name = _desanitize_name(raw_name)

            if is_mangled_property_name(desanitized_name):
                property_name = demangle_property_name(desanitized_name)
                if raw_name in temporal_props_set:
                    # Convert epoch float back to datetime.
                    if isinstance(raw_value, (int, float)):
                        node_properties[property_name] = datetime.fromtimestamp(
                            raw_value, tz=UTC,
                        )
                    else:
                        node_properties[property_name] = raw_value
                else:
                    node_properties[property_name] = raw_value
            elif is_mangled_embedding_name(desanitized_name):
                embedding_name = demangle_embedding_name(desanitized_name)
                embedding_value = cast(list[float], raw_value)
                # Look up the similarity metric from the companion property.
                sim_metric_prop_name = _sanitize_name(
                    _similarity_metric_property_name(embedding_name),
                )
                sim_metric_str = raw_props.get(sim_metric_prop_name, "cosine")
                similarity_metric = SimilarityMetric(sim_metric_str)
                node_embeddings[embedding_name] = (
                    embedding_value,
                    similarity_metric,
                )

        nodes.append(
            Node(
                uid=uid,
                properties=node_properties,
                embeddings=node_embeddings,
            ),
        )

    return nodes


def _build_query_filter(
    entity_query_alias: str,
    property_filter: FilterExpr | None,
) -> tuple[str, dict[str, Any]]:
    """Build a WHERE clause and params dict from a FilterExpr."""
    if property_filter is None:
        return "TRUE", {}

    return _render_filter_expr(entity_query_alias, property_filter)


def _render_filter_expr(
    entity_query_alias: str,
    expr: FilterExpr,
) -> tuple[str, dict[str, Any]]:
    """Render a FilterExpr tree into a Cypher WHERE clause + params."""
    if isinstance(expr, FilterComparison):
        sanitized_field = _sanitize_name(mangle_property_name(expr.field))
        field_ref = f"{entity_query_alias}.{sanitized_field}"
        param_name = _sanitize_name(f"filter_expr_param_{uuid4()}")

        params: dict[str, Any] = {}

        if expr.op in (">", "<", ">=", "<=", "=", "!=", "<>"):
            op = "<>" if expr.op == "!=" else expr.op
            value = expr.value
            if isinstance(value, datetime):
                value = value.timestamp()
            condition = f"{field_ref} {op} ${param_name}"
            params[param_name] = value
        elif expr.op == "in":
            if not isinstance(expr.value, list):
                raise ValueError("IN comparison requires a list of values")
            condition = f"{field_ref} IN ${param_name}"
            params[param_name] = [
                v.timestamp() if isinstance(v, datetime) else v
                for v in expr.value
            ]
        elif expr.op == "is_null":
            condition = f"{field_ref} IS NULL"
        elif expr.op == "is_not_null":
            condition = f"{field_ref} IS NOT NULL"
        else:
            raise ValueError(f"Unsupported operator: {expr.op}")
        return condition, params

    if isinstance(expr, FilterAnd):
        left_cond, left_params = _render_filter_expr(entity_query_alias, expr.left)
        right_cond, right_params = _render_filter_expr(entity_query_alias, expr.right)
        condition = f"({left_cond}) AND ({right_cond})"
        return condition, left_params | right_params

    if isinstance(expr, FilterOr):
        left_cond, left_params = _render_filter_expr(entity_query_alias, expr.left)
        right_cond, right_params = _render_filter_expr(entity_query_alias, expr.right)
        condition = f"({left_cond}) OR ({right_cond})"
        return condition, left_params | right_params

    raise TypeError(f"Unsupported filter expression type: {type(expr)!r}")


def _query_lexicographic_relational_requirements(
    entity_query_alias: str,
    sanitized_by_properties: list[str],
    starting_at: list[OrderedPropertyValue | None],
    order_ascending: list[bool],
) -> str:
    """Build lexicographic comparison conditions for directional search."""
    lexicographic_reqs: list[str] = []

    for index, sanitized_by_property in enumerate(sanitized_by_properties):
        parts: list[str] = []

        if starting_at[index] is None:
            parts.append(
                f"{entity_query_alias}.{sanitized_by_property} IS NOT NULL"
            )
        else:
            op = ">" if order_ascending[index] else "<"
            parts.append(
                f"{entity_query_alias}.{sanitized_by_property} {op} $starting_at_{index}"
            )

        # Equal constraints for preceding properties.
        for eq_index in range(index):
            if starting_at[eq_index] is None:
                parts.append(
                    f"{entity_query_alias}.{sanitized_by_properties[eq_index]} IS NOT NULL"
                )
            else:
                parts.append(
                    f"{entity_query_alias}.{sanitized_by_properties[eq_index]} = $starting_at_{eq_index}"
                )

        lexicographic_reqs.append(f"({' AND '.join(parts)})")

    return f"({' OR '.join(lexicographic_reqs)})"
