"""FalkorDB-backed semantic storage implementation."""

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import numpy as np
from pydantic import InstanceOf

from memmachine.common.data_types import SimilarityMetric
from memmachine.common.errors import InvalidArgumentError
from memmachine.common.episode_store.episode_model import EpisodeIdT
from memmachine.common.filter.filter_parser import (
    And,
    Comparison,
    FilterExpr,
    Or,
)
from memmachine.common.vector_graph_store import (
    Edge,
    EntityType,
    Node,
    VectorGraphStore,
)
from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
    _sanitize_name,
)
from memmachine.semantic_memory.semantic_model import (
    FeatureIdT,
    SemanticFeature,
    SetIdT,
)
from memmachine.semantic_memory.storage.storage_base import (
    SemanticStorage,
)

logger = logging.getLogger(__name__)


class FalkorDBSemanticStorage(SemanticStorage):
    """SemanticStorage implementation using a VectorGraphStore (FalkorDB)."""

    FEATURE_COLLECTION = "Feature"
    HISTORY_COLLECTION = "Episode"
    SET_COLLECTION = "Set"

    CITATION_RELATION = "CITES"
    HAS_HISTORY_RELATION = "HAS_HISTORY"
    INGESTED_HISTORY_COLLECTION = "SetIngestedHistory"

    def __init__(self, store: VectorGraphStore) -> None:
        """Initialize with a VectorGraphStore instance."""
        self._store = store

    def _get_col(self, base: str, workspace_id: str | None = None, observer_peer_id: str | None = None) -> str:
        """Get the collection name, optionally scoped by workspace and peer."""
        return base

    async def startup(self) -> None:
        """Initialize the storage."""
        pass

    async def cleanup(self) -> None:
        """Clean up resources."""
        await self._store.close()

    async def delete_all(self) -> None:
        """Delete all semantic data."""
        await self._store.delete_all_data()

    async def reset_set_ids(self, set_ids: list[SetIdT]) -> None:
        """Reset set ids (delete features in these sets)."""
        feature_col = _sanitize_name(self.FEATURE_COLLECTION)
        query = (
            f"MATCH (f:{feature_col})\n"
            "WHERE f.set_id IN $set_ids\n"
            "DETACH DELETE f"
        )
        await self._store.execute_query(
            query,
            {"set_ids": [str(sid) for sid in set_ids]}
        )

    async def get_feature(
        self,
        feature_id: FeatureIdT,
        load_citations: bool = False,
    ) -> SemanticFeature | None:
        nodes = await self._store.get_nodes(
            collection=self.FEATURE_COLLECTION,
            node_uids=[str(feature_id)],
        )
        if not nodes:
            return None
        
        node = nodes[0]
        citations: list[EpisodeIdT] | None = None
        if load_citations:
            related = await self._store.search_related_nodes(
                relation=self.CITATION_RELATION,
                this_collection=self.FEATURE_COLLECTION,
                other_collection=self.HISTORY_COLLECTION,
                this_node_uid=str(feature_id),
                find_sources=False,
                find_targets=True
            )
            citations = [EpisodeIdT(n.uid) for n in related]

        return self._node_to_feature(node, citations)

    async def add_feature(
        self,
        *,
        set_id: SetIdT,
        category_name: str,
        feature: str,
        value: str,
        tag: str,
        embedding: InstanceOf[np.ndarray],
        workspace_id: str | None = None,
        observer_peer_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> FeatureIdT:
        uid = FeatureIdT(str(uuid4()))
        props = {
            "set_id": set_id,
            "workspace_id": workspace_id or "ws_legacy",
            "observer_peer_id": observer_peer_id or "default",
            "semantic_category_id": category_name,
            "tag_id": tag,
            "feature": feature,
            "value": value,
            "created_at": datetime.now(UTC).isoformat(),
            "updated_at": datetime.now(UTC).isoformat(),
        }
        if metadata:
            for k, v in metadata.items():
                props[f"metadata.{k}"] = v

        node = Node(
            uid=uid,
            properties=props,
            embeddings={"embedding": (embedding, SimilarityMetric.COSINE)}
        )
        col = self._get_col(self.FEATURE_COLLECTION, workspace_id, observer_peer_id)
        await self._store.add_nodes(collection=col, nodes=[node])
        return uid

    async def update_feature(
        self,
        feature_id: FeatureIdT,
        *,
        set_id: SetIdT | None = None,
        category_name: str | None = None,
        feature: str | None = None,
        value: str | None = None,
        tag: str | None = None,
        embedding: InstanceOf[np.ndarray] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        set_clauses = []
        params = {"uid": str(feature_id)}

        props_to_update = {}
        if set_id is not None: props_to_update["set_id"] = set_id
        if category_name is not None: props_to_update["semantic_category_id"] = category_name
        if feature is not None: props_to_update["feature"] = feature
        if value is not None: props_to_update["value"] = value
        if tag is not None: props_to_update["tag_id"] = tag
        if metadata is not None:
             for k, v in metadata.items():
                 props_to_update[f"metadata.{k}"] = v
        
        if props_to_update:
            await self._store.update_node_properties(
                collection=self.FEATURE_COLLECTION,
                node_uid=str(feature_id),
                properties=props_to_update
            )
            
        if embedding is not None:
            emb_list = embedding.tolist()
            feature_col = _sanitize_name(self.FEATURE_COLLECTION)
            query = (
                f"MATCH (n:{feature_col} {{uid: $uid}})\n"
                "SET n.s_embedding_embedding = vecf32($emb)"
            )
            await self._store.execute_query(query, {"uid": str(feature_id), "emb": emb_list})

        if props_to_update or embedding is not None:
             await self._store.update_node_properties(
                collection=self.FEATURE_COLLECTION,
                node_uid=str(feature_id),
                properties={"updated_at": datetime.now(UTC).isoformat()}
             )

    async def delete_features(self, feature_ids: list[FeatureIdT]) -> None:
        await self._store.delete_nodes(
            collection=self.FEATURE_COLLECTION,
            node_uids=[str(fid) for fid in feature_ids]
        )

    async def get_feature_set(
        self,
        *,
        filter_expr: FilterExpr | None = None,
        page_size: int | None = None,
        page_num: int | None = None,
        vector_search_opts: SemanticStorage.VectorSearchOpts | None = None,
        tag_threshold: int | None = None,
        load_citations: bool = False,
    ) -> list[SemanticFeature]:
        limit = page_size if page_size else 1000
        offset = None

        if page_num is not None:
            if page_size is None:
                raise InvalidArgumentError("page_size must be provided when page_num is used")
            # Test passes page_num=0 -> offset 0. page_num=1 -> offset page_size.
            # So offset = page_num * page_size.
            if page_num < 0:
                raise InvalidArgumentError("page_num must be >= 0")
            offset = page_num * page_size
            limit = page_size
        
        mapped_filter = self._map_filter_fields(filter_expr)
        
        if vector_search_opts:
            min_similarity = None
            if vector_search_opts.min_distance is not None:
                min_similarity = vector_search_opts.min_distance

            nodes = await self._store.search_similar_nodes(
                collection=self.FEATURE_COLLECTION,
                embedding_name="embedding",
                query_embedding=vector_search_opts.query_embedding.tolist(),
                limit=limit,
                offset=offset,
                property_filter=mapped_filter,
                min_similarity=min_similarity,
            )
        else:
            nodes = await self._store.search_matching_nodes(
                collection=self.FEATURE_COLLECTION,
                limit=limit,
                offset=offset,
                property_filter=mapped_filter
            )

        features = []
        for n in nodes:
            citations = None
            if load_citations:
                related = await self._store.search_related_nodes(
                    relation=self.CITATION_RELATION,
                    this_collection=self.FEATURE_COLLECTION,
                    other_collection=self.HISTORY_COLLECTION,
                    this_node_uid=str(n.uid),
                    find_sources=False,
                    find_targets=True
                )
                citations = [EpisodeIdT(rel.uid) for rel in related]
            features.append(self._node_to_feature(n, citations))
            
        return features

    async def delete_feature_set(
        self,
        *,
        filter_expr: FilterExpr | None = None,
    ) -> None:
        mapped_filter = self._map_filter_fields(filter_expr)
        nodes = await self._store.search_matching_nodes(
            collection=self.FEATURE_COLLECTION,
            property_filter=mapped_filter
        )
        if nodes:
            await self._store.delete_nodes(
                collection=self.FEATURE_COLLECTION, 
                node_uids=[n.uid for n in nodes]
            )

    async def add_citations(
        self,
        feature_id: FeatureIdT,
        history_ids: list[EpisodeIdT],
    ) -> None:
        feature_col = _sanitize_name(self.FEATURE_COLLECTION)
        history_col = _sanitize_name(self.HISTORY_COLLECTION)
        citations_rel = _sanitize_name(self.CITATION_RELATION)
        for hid in history_ids:
             query = (
                 f"MATCH (f:{feature_col} {{uid: $fid}})\n"
                 f"MERGE (h:{history_col} {{uid: $hid}})\n"
                 f"MERGE (f)-[:{citations_rel}]->(h)"
             )
             await self._store.execute_query(
                 query,
                 {"fid": str(feature_id), "hid": str(hid)}
             )

    async def get_history_messages(
        self,
        *,
        set_ids: list[SetIdT] | None = None,
        limit: int | None = None,
        is_ingested: bool | None = None,
        workspace_id: str | None = None,
        observer_peer_id: str | None = None,
    ) -> list[EpisodeIdT]:
        set_col = _sanitize_name(self.SET_COLLECTION)
        history_col = _sanitize_name(self.HISTORY_COLLECTION)
        has_history_rel = _sanitize_name(self.HAS_HISTORY_RELATION)
        match_clause = f"MATCH (s:{set_col})-[r:{has_history_rel}]->(h:{history_col})"
        where_parts = []
        params: dict[str, Any] = {}
        
        if set_ids:
            where_parts.append("s.uid IN $set_ids")
            params["set_ids"] = [str(sid) for sid in set_ids]
            
        if is_ingested is not None:
            where_parts.append("r.ingested = $ingested")
            params["ingested"] = is_ingested

        if workspace_id:
            where_parts.append("h.workspace_id = $workspace_id")
            params["workspace_id"] = workspace_id
        
        if observer_peer_id:
            where_parts.append("h.observer_peer_id = $observer_peer_id")
            params["observer_peer_id"] = observer_peer_id
            
        query = match_clause
        if where_parts:
            query += " WHERE " + " AND ".join(where_parts)
            
        query += " RETURN h.uid"
        if limit is not None:
            query += f" LIMIT {limit}"
            
        result = await self._store.execute_query(query, params)
        if result.result_set:
            return [EpisodeIdT(row[0]) for row in result.result_set]
        return []

    async def get_history_messages_count(
        self,
        *,
        set_ids: list[SetIdT] | None = None,
        is_ingested: bool | None = None,
        workspace_id: str | None = None,
        observer_peer_id: str | None = None,
    ) -> int:
        set_col = _sanitize_name(self.SET_COLLECTION)
        history_col = _sanitize_name(self.HISTORY_COLLECTION)
        has_history_rel = _sanitize_name(self.HAS_HISTORY_RELATION)
        match_clause = f"MATCH (s:{set_col})-[r:{has_history_rel}]->(h:{history_col})"
        where_parts = []
        params = {}
        
        if set_ids:
            where_parts.append("s.uid IN $set_ids")
            params["set_ids"] = [str(sid) for sid in set_ids]
            
        if is_ingested is not None:
            where_parts.append("r.ingested = $ingested")
            params["ingested"] = is_ingested

        if workspace_id:
            where_parts.append("h.workspace_id = $workspace_id")
            params["workspace_id"] = workspace_id
        
        if observer_peer_id:
            where_parts.append("h.observer_peer_id = $observer_peer_id")
            params["observer_peer_id"] = observer_peer_id
            
        query = match_clause
        if where_parts:
            query += " WHERE " + " AND ".join(where_parts)
            
        query += " RETURN count(r)"
        result = await self._store.execute_query(query, params)
        if result.result_set:
            return int(result.result_set[0][0])
        return 0

    async def mark_messages_ingested(
        self,
        *,
        set_id: SetIdT,
        history_ids: list[EpisodeIdT],
        workspace_id: str | None = None,
        observer_peer_id: str | None = None,
    ) -> None:
        set_col = _sanitize_name(self.SET_COLLECTION)
        history_col = _sanitize_name(self.HISTORY_COLLECTION)
        has_history_rel = _sanitize_name(self.HAS_HISTORY_RELATION)
        query = (
            f"MATCH (s:{set_col} {{uid: $set_id}})-[r:{has_history_rel}]->(h:{history_col})\n"
            "WHERE h.uid IN $history_ids\n"
        )
        params = {"set_id": str(set_id), "history_ids": [str(hid) for hid in history_ids]}
        
        if workspace_id:
            query += " AND h.workspace_id = $workspace_id\n"
            params["workspace_id"] = workspace_id
        if observer_peer_id:
            query += " AND h.observer_peer_id = $observer_peer_id\n"
            params["observer_peer_id"] = observer_peer_id

        query += "SET r.ingested = true, r.ingested_at = timestamp()"
        
        await self._store.execute_query(query, params)

    async def add_history_to_set(
        self,
        set_id: SetIdT,
        history_id: EpisodeIdT,
        workspace_id: str | None = None,
        observer_peer_id: str | None = None,
    ) -> None:
        set_col = _sanitize_name(self.SET_COLLECTION)
        history_col = _sanitize_name(self.HISTORY_COLLECTION)
        has_history_rel = _sanitize_name(self.HAS_HISTORY_RELATION)
        
        query = (
            f"MERGE (s:{set_col} {{uid: $set_id}})\n"
            f"MERGE (h:{history_col} {{uid: $history_id}})\n"
            f"ON CREATE SET h.workspace_id = $ws, h.observer_peer_id = $peer\n"
            f"MERGE (s)-[r:{has_history_rel} {{workspace_id: $ws, observer_peer_id: $peer}}]->(h)\n"
            "ON CREATE SET r.ingested = false, r.created_at = timestamp()\n"
        )
        await self._store.execute_query(
            query,
            {
                "set_id": str(set_id), 
                "history_id": str(history_id),
                "ws": workspace_id or "ws_legacy",
                "peer": observer_peer_id or "default"
            }
        )

    async def delete_history(self, history_ids: list[EpisodeIdT]) -> None:
        history_col = _sanitize_name(self.HISTORY_COLLECTION)
        query = (
            f"MATCH (h:{history_col})\n"
            "WHERE h.uid IN $history_ids\n"
            "DETACH DELETE h"
        )
        await self._store.execute_query(
            query,
            {"history_ids": [str(hid) for hid in history_ids]}
        )

    async def delete_history_set(self, set_ids: list[SetIdT]) -> None:
         set_col = _sanitize_name(self.SET_COLLECTION)
         query = (
            f"MATCH (s:{set_col})\n"
            "WHERE s.uid IN $set_ids\n"
            "DETACH DELETE s"
        )
         await self._store.execute_query(
            query,
            {"set_ids": [str(sid) for sid in set_ids]}
        )

    async def get_history_set_ids(
        self,
        *,
        min_uningested_messages: int | None = None,
        older_than: datetime | None = None,
        workspace_id: str | None = None,
        observer_peer_id: str | None = None,
    ) -> list[SetIdT]:
        # Find sets with uningested messages
        set_col = _sanitize_name(self.SET_COLLECTION)
        history_col = _sanitize_name(self.HISTORY_COLLECTION)
        has_history_rel = _sanitize_name(self.HAS_HISTORY_RELATION)
        
        query = (
            f"MATCH (s:{set_col})\n"
            f"OPTIONAL MATCH (s)-[r:{has_history_rel}]->(h:{history_col})\n"
            f"WITH s, \n"
            f"r.workspace_id as ws, r.observer_peer_id as peer, \n"
            f"sum(CASE WHEN r.ingested = false THEN 1 ELSE 0 END) as uningested_count, \n"
            f"min(CASE WHEN r.ingested = false THEN r.created_at ELSE NULL END) as oldest_msg_ts\n"
        )
        
        params: dict[str, Any] = {}
        where_parts = []
        if workspace_id:
            where_parts.append("ws = $workspace_id")
            params["workspace_id"] = workspace_id
        if observer_peer_id:
            where_parts.append("peer = $observer_peer_id")
            params["observer_peer_id"] = observer_peer_id
        
        if where_parts:
             query += "WHERE " + " AND ".join(where_parts) + "\n"

        having_parts = []
        if min_uningested_messages is not None:
            having_parts.append(f"uningested_count >= $min_count")
            params["min_count"] = min_uningested_messages
            
        if older_than is not None:
             limit_ms = int(older_than.timestamp() * 1000)
             having_parts.append(f"oldest_msg_ts < $limit_ms")
             params["limit_ms"] = limit_ms
            
        if having_parts:
            query += "WHERE (" + " OR ".join(having_parts) + ") AND ws IS NOT NULL\n"
        else:
            query += "WHERE ws IS NOT NULL\n"
            
        query += "RETURN s.uid, ws, peer"
        
        result = await self._store.execute_query(query, params)
        if not result.result_set:
            return []
            
        return [(SetIdT(row[0]), row[1], row[2]) for row in result.result_set]

    def _map_filter_fields(self, expr: FilterExpr | None) -> FilterExpr | None:
        """Map logical field names to storage property names."""
        if expr is None:
            return None
        
        if isinstance(expr, Comparison):
            field = expr.field
            value = expr.value
            if field == "category_name":
                field = "semantic_category_id"
            elif field == "tag":
                field = "tag_id"
            elif field == "workspace_id":
                field = "workspace_id"
            elif field == "observer_peer_id":
                field = "observer_peer_id"
            
            # Serialize datetime values to ISO strings
            if isinstance(value, datetime):
                value = value.isoformat()
            elif isinstance(value, list):
                value = [
                    v.isoformat() if isinstance(v, datetime) else v 
                    for v in value
                ]
                
            return Comparison(field=field, op=expr.op, value=value)
            
        if isinstance(expr, And):
            return And(
                left=self._map_filter_fields(expr.left),
                right=self._map_filter_fields(expr.right),
            )
            
        if isinstance(expr, Or):
            return Or(
                left=self._map_filter_fields(expr.left),
                right=self._map_filter_fields(expr.right),
            )
            
        return expr

    async def get_set_ids_starts_with(self, prefix: str) -> list[SetIdT]:
        set_col = _sanitize_name(self.SET_COLLECTION)
        feature_col = _sanitize_name(self.FEATURE_COLLECTION)
        
        # Property name for set_id is mangled then sanitized
        # mangle("set_id") -> "property_set_id"
        prop_set_id = _sanitize_name("property_set_id")
        
        query_sets = (
             f"MATCH (s:{set_col})\n"
             "WHERE s.uid STARTS WITH $prefix\n"
             "RETURN DISTINCT s.uid"
        )
        
        query_features = (
             f"MATCH (f:{feature_col})\n"
             f"WHERE f.{prop_set_id} STARTS WITH $prefix\n"
             f"RETURN DISTINCT f.{prop_set_id}"
        )
        
        ids = set()
        res1 = await self._store.execute_query(query_sets, {"prefix": prefix})
        if res1.result_set:
            ids.update(row[0] for row in res1.result_set)
            
        res2 = await self._store.execute_query(query_features, {"prefix": prefix})
        if res2.result_set:
            ids.update(row[0] for row in res2.result_set)
            
        return sorted([SetIdT(i) for i in ids if i])

    def _node_to_feature(self, node: Node, citations: list[EpisodeIdT] | None) -> SemanticFeature:
        props = node.properties
        meta = {}
        for k, v in props.items():
            if k.startswith("metadata."):
                meta[k[9:]] = v
        
        return SemanticFeature(
            metadata=SemanticFeature.Metadata(
                id=FeatureIdT(node.uid),
                citations=citations,
                other=meta or None
            ),
            set_id=props.get("set_id", ""),
            category=props.get("semantic_category_id", ""),
            tag=props.get("tag_id", ""),
            feature_name=props.get("feature", ""),
            value=props.get("value", "")
        )
