from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio

from memmachine.common.data_types import SimilarityMetric
from memmachine.common.filter.filter_parser import (
    And as FilterAnd,
)
from memmachine.common.filter.filter_parser import (
    Comparison as FilterComparison,
)
from memmachine.common.filter.filter_parser import (
    Or as FilterOr,
)
from memmachine.common.vector_graph_store.data_types import Edge, Node
from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
    FalkorDBVectorGraphStore,
    FalkorDBVectorGraphStoreParams,
)
from tests.memmachine.conftest import is_docker_available

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def falkordb_params():
    if not is_docker_available():
        pytest.skip("Docker is not available")

    from testcontainers.generic import ServerContainer

    with ServerContainer(
        image="falkordb/falkordb:latest",
        port=6379,
    ) as container:
        host = container.get_container_host_ip()
        port = int(container.get_exposed_port(6379))
        yield FalkorDBVectorGraphStoreParams(
            host=host,
            port=port,
            password="",
            graph_name="test_memmachine",
            force_exact_similarity_search=True,
            range_index_creation_threshold=0,
            vector_index_creation_threshold=0,
        )


@pytest.fixture(scope="module")
def vector_graph_store(falkordb_params):
    return FalkorDBVectorGraphStore(falkordb_params)


@pytest.fixture(scope="module")
def vector_graph_store_ann(falkordb_params):
    return FalkorDBVectorGraphStore(
        FalkorDBVectorGraphStoreParams(
            host=falkordb_params.host,
            port=falkordb_params.port,
            password="",
            graph_name="test_memmachine",
            force_exact_similarity_search=False,
            range_index_creation_threshold=0,
            vector_index_creation_threshold=0,
        ),
    )


@pytest_asyncio.fixture(autouse=True)
async def db_cleanup(vector_graph_store):
    await vector_graph_store.delete_all_data()
    yield


@pytest.mark.asyncio
async def test_add_nodes(vector_graph_store):
    nodes = []
    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)

    nodes = [
        Node(
            uid=str(uuid4()),
            properties={"name": "Node1"},
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Node2"},
        ),
        Node(
            uid=str(uuid4()),
            properties={
                "name": "Node3",
                "time": datetime.now(tz=UTC),
                "none_value": None,
            },
            embeddings={
                "embedding_name": (
                    [0.1, 0.2, 0.3],
                    SimilarityMetric.COSINE,
                ),
            },
        ),
    ]

    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)

    fetched = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[node.uid for node in nodes],
    )
    assert len(fetched) == len(nodes)


@pytest.mark.asyncio
async def test_add_edges(vector_graph_store):
    node1_uid = str(uuid4())
    node2_uid = str(uuid4())
    node3_uid = str(uuid4())

    nodes = [
        Node(uid=node1_uid, properties={"name": "Node1"}),
        Node(uid=node2_uid, properties={"name": "Node2"}),
        Node(
            uid=node3_uid,
            properties={
                "name": "Node3",
                "time": datetime.now(tz=UTC),
            },
            embeddings={
                "embedding_name": (
                    [0.1, 0.2, 0.3],
                    SimilarityMetric.COSINE,
                ),
            },
        ),
    ]

    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)

    edges = []
    await vector_graph_store.add_edges(
        relation="RELATED_TO",
        source_collection="Entity",
        target_collection="Entity",
        edges=edges,
    )

    related_to_edges = [
        Edge(
            uid=str(uuid4()),
            source_uid=node1_uid,
            target_uid=node2_uid,
            properties={"description": "Node1 to Node2", "time": datetime.now(tz=UTC)},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node2_uid,
            target_uid=node1_uid,
            properties={"description": "Node2 to Node1"},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node1_uid,
            target_uid=node3_uid,
            properties={"description": "Node1 to Node3"},
            embeddings={
                "embedding_name": (
                    [0.4, 0.5, 0.6],
                    SimilarityMetric.DOT,
                ),
            },
        ),
    ]

    is_edges = [
        Edge(
            uid=str(uuid4()),
            source_uid=node1_uid,
            target_uid=node1_uid,
            properties={"description": "Node1 loop"},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node2_uid,
            target_uid=node2_uid,
            properties={"description": "Node2 loop"},
        ),
    ]

    await vector_graph_store.add_edges(
        relation="RELATED_TO",
        source_collection="Entity",
        target_collection="Entity",
        edges=related_to_edges,
    )
    await vector_graph_store.add_edges(
        relation="IS",
        source_collection="Entity",
        target_collection="Entity",
        edges=is_edges,
    )


@pytest.mark.asyncio
async def test_search_similar_nodes(vector_graph_store, vector_graph_store_ann):
    nodes = [
        Node(
            uid=str(uuid4()),
            properties={"name": "Node1"},
            embeddings={
                "embedding1": ([1000.0, 0.0], SimilarityMetric.COSINE),
            },
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Node2", "include?": "yes"},
            embeddings={
                "embedding1": ([10.0, 10.0], SimilarityMetric.COSINE),
            },
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Node3", "include?": "no"},
            embeddings={
                "embedding1": ([-100.0, 0.0], SimilarityMetric.COSINE),
            },
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Node4", "include?": "no"},
            embeddings={
                "embedding1": ([-100.0, -1.0], SimilarityMetric.COSINE),
            },
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Node5", "include?": "no"},
            embeddings={
                "embedding1": ([-100.0, -2.0], SimilarityMetric.COSINE),
            },
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Node6", "include?": "no"},
            embeddings={
                "embedding1": ([-100.0, -3.0], SimilarityMetric.COSINE),
            },
        ),
    ]

    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)

    # Exact similarity search (brute force).
    results = await vector_graph_store.search_similar_nodes(
        collection="Entity",
        query_embedding=[1.0, 0.0],
        embedding_name="embedding1",
        similarity_metric=SimilarityMetric.COSINE,
        limit=5,
    )
    assert len(results) == 5
    assert results[0].properties["name"] == "Node1"

    # With property filter.
    results = await vector_graph_store.search_similar_nodes(
        collection="Entity",
        query_embedding=[1.0, 0.0],
        embedding_name="embedding1",
        similarity_metric=SimilarityMetric.COSINE,
        limit=5,
        property_filter=FilterComparison(
            field="include?",
            op="=",
            value="yes",
        ),
    )
    assert len(results) == 1
    assert results[0].properties["name"] == "Node2"

    # With OR filter.
    results = await vector_graph_store.search_similar_nodes(
        collection="Entity",
        query_embedding=[1.0, 0.0],
        embedding_name="embedding1",
        similarity_metric=SimilarityMetric.COSINE,
        limit=5,
        property_filter=FilterOr(
            left=FilterComparison(field="include?", op="=", value="yes"),
            right=FilterComparison(field="include?", op="is_null", value=None),
        ),
    )
    assert len(results) == 2
    assert results[0].properties["name"] == "Node1"

    # ANN search (indexed).
    results = await vector_graph_store_ann.search_similar_nodes(
        collection="Entity",
        query_embedding=[1.0, 0.0],
        embedding_name="embedding1",
        similarity_metric=SimilarityMetric.COSINE,
        limit=5,
    )
    assert 0 < len(results) <= 5


@pytest.mark.asyncio
async def test_search_related_nodes(vector_graph_store):
    node1_uid = str(uuid4())
    node2_uid = str(uuid4())
    node3_uid = str(uuid4())
    node4_uid = str(uuid4())

    nodes = [
        Node(uid=node1_uid, properties={"name": "Node1"}),
        Node(uid=node2_uid, properties={"name": "Node2", "extra!": "something"}),
        Node(uid=node3_uid, properties={"name": "Node3", "marker?": "A"}),
        Node(uid=node4_uid, properties={"name": "Node4", "marker?": "B"}),
    ]

    related_to_edges = [
        Edge(
            uid=str(uuid4()),
            source_uid=node1_uid,
            target_uid=node2_uid,
            properties={"description": "Node1 to Node2"},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node2_uid,
            target_uid=node1_uid,
            properties={"description": "Node2 to Node1"},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node3_uid,
            target_uid=node2_uid,
            properties={"description": "Node3 to Node2", "extra": 1},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node3_uid,
            target_uid=node4_uid,
            properties={"description": "Node3 to Node4", "extra": 2},
        ),
    ]

    is_edges = [
        Edge(
            uid=str(uuid4()),
            source_uid=node1_uid,
            target_uid=node1_uid,
            properties={"description": "Node1 loop"},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node2_uid,
            target_uid=node2_uid,
            properties={"description": "Node2 loop"},
        ),
        Edge(
            uid=str(uuid4()),
            source_uid=node3_uid,
            target_uid=node3_uid,
            properties={"description": "Node3 loop"},
        ),
    ]

    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)
    await vector_graph_store.add_edges(
        relation="RELATED_TO",
        source_collection="Entity",
        target_collection="Entity",
        edges=related_to_edges,
    )
    await vector_graph_store.add_edges(
        relation="RELATED_TO",
        source_collection="Entity",
        target_collection="Entity",
        edges=is_edges,
    )

    # Both directions.
    results = await vector_graph_store.search_related_nodes(
        relation="RELATED_TO",
        other_collection="Entity",
        this_collection="Entity",
        this_node_uid=node1_uid,
    )
    assert len(results) == 2
    names = {r.properties["name"] for r in results}
    assert names == {"Node1", "Node2"}

    # With node property filter.
    results = await vector_graph_store.search_related_nodes(
        relation="RELATED_TO",
        other_collection="Entity",
        this_collection="Entity",
        this_node_uid=node1_uid,
        node_property_filter=FilterComparison(
            field="extra!",
            op="=",
            value="something",
        ),
    )
    assert len(results) == 1
    assert results[0].properties["name"] == "Node2"

    # Targets only.
    results = await vector_graph_store.search_related_nodes(
        relation="RELATED_TO",
        other_collection="Entity",
        this_collection="Entity",
        this_node_uid=node2_uid,
        find_sources=False,
    )
    assert len(results) == 2
    names = {r.properties["name"] for r in results}
    assert names == {"Node1", "Node2"}

    # Sources only.
    results = await vector_graph_store.search_related_nodes(
        relation="RELATED_TO",
        other_collection="Entity",
        this_collection="Entity",
        this_node_uid=node3_uid,
        find_targets=False,
    )
    assert len(results) == 1
    assert results[0].properties["name"] == "Node3"

    # Edge property filter.
    results = await vector_graph_store.search_related_nodes(
        relation="RELATED_TO",
        other_collection="Entity",
        this_collection="Entity",
        this_node_uid=node3_uid,
        edge_property_filter=FilterComparison(
            field="extra",
            op="=",
            value=1,
        ),
    )
    assert len(results) == 1


@pytest.mark.asyncio
async def test_search_directional_nodes(vector_graph_store):
    time = datetime.now(tz=UTC)
    delta = timedelta(days=1)

    nodes = [
        Node(
            uid=str(uuid4()),
            properties={"name": "Event1", "timestamp": time},
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Event2", "timestamp": time + delta, "include?": "yes"},
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Event3", "timestamp": time + 2 * delta},
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Event4", "timestamp": time + 3 * delta, "include?": "yes"},
        ),
    ]

    await vector_graph_store.add_nodes(collection="Event", nodes=nodes)

    results = await vector_graph_store.search_directional_nodes(
        collection="Event",
        by_properties=["timestamp"],
        starting_at=[time + delta],
        order_ascending=[True],
        include_equal_start=True,
        limit=2,
    )
    assert len(results) == 2
    assert results[0].properties["name"] == "Event2"
    assert results[1].properties["name"] == "Event3"

    results = await vector_graph_store.search_directional_nodes(
        collection="Event",
        by_properties=["timestamp"],
        starting_at=[time + delta],
        order_ascending=[True],
        include_equal_start=True,
        limit=2,
        property_filter=FilterComparison(
            field="include?",
            op="=",
            value="yes",
        ),
    )
    assert len(results) == 2
    assert results[0].properties["name"] == "Event2"
    assert results[1].properties["name"] == "Event4"

    results = await vector_graph_store.search_directional_nodes(
        collection="Event",
        by_properties=["timestamp"],
        starting_at=[time + delta],
        order_ascending=[False],
        include_equal_start=True,
        limit=2,
    )
    assert len(results) == 2
    assert results[0].properties["name"] == "Event2"
    assert results[1].properties["name"] == "Event1"

    results = await vector_graph_store.search_directional_nodes(
        collection="Event",
        by_properties=["timestamp"],
        starting_at=[time + delta],
        order_ascending=[True],
        include_equal_start=False,
        limit=2,
    )
    assert len(results) == 2
    assert results[0].properties["name"] == "Event3"
    assert results[1].properties["name"] == "Event4"

    results = await vector_graph_store.search_directional_nodes(
        collection="Event",
        by_properties=["timestamp"],
        starting_at=[time + delta],
        order_ascending=[False],
        include_equal_start=False,
        limit=2,
    )
    assert len(results) == 1
    assert results[0].properties["name"] == "Event1"

    results = await vector_graph_store.search_directional_nodes(
        collection="Event",
        by_properties=["timestamp"],
        starting_at=[None],
        order_ascending=[False],
        limit=2,
    )
    assert len(results) == 2
    assert results[0].properties["name"] == "Event4"
    assert results[1].properties["name"] == "Event3"


@pytest.mark.asyncio
async def test_search_matching_nodes(vector_graph_store):
    person_nodes = [
        Node(
            uid=str(uuid4()),
            properties={
                "name": "Alice",
                "age!with$pecialchars": 30,
                "city": "San Francisco",
                "title": "Engineer",
            },
        ),
        Node(
            uid=str(uuid4()),
            properties={
                "name": "Bob",
                "age!with$pecialchars": 25,
                "city": "Los Angeles",
                "title": "Designer",
            },
        ),
        Node(
            uid=str(uuid4()),
            properties={"name": "Charlie", "city": "New York"},
        ),
        Node(
            uid=str(uuid4()),
            properties={
                "name": "David",
                "age!with$pecialchars": 30,
                "city": "New York",
                "none_value": None,
            },
        ),
    ]

    robot_nodes = [
        Node(
            uid=str(uuid4()),
            properties={"name": "Eve", "city": "Axiom"},
        ),
    ]

    await vector_graph_store.add_nodes(collection="Person", nodes=person_nodes)
    await vector_graph_store.add_nodes(collection="Robot", nodes=robot_nodes)

    results = await vector_graph_store.search_matching_nodes(collection="Person")
    assert len(results) == 4

    results = await vector_graph_store.search_matching_nodes(collection="Robot")
    assert len(results) == 1

    results = await vector_graph_store.search_matching_nodes(
        collection="Person",
        property_filter=FilterComparison(field="city", op="=", value="New York"),
    )
    assert len(results) == 2

    results = await vector_graph_store.search_matching_nodes(
        collection="Person",
        property_filter=FilterAnd(
            left=FilterComparison(field="city", op="=", value="San Francisco"),
            right=FilterComparison(field="age!with$pecialchars", op="=", value=20),
        ),
    )
    assert len(results) == 0

    results = await vector_graph_store.search_matching_nodes(
        collection="Person",
        property_filter=FilterAnd(
            left=FilterComparison(field="city", op="=", value="New York"),
            right=FilterComparison(field="age!with$pecialchars", op="=", value=30),
        ),
    )
    assert len(results) == 1

    results = await vector_graph_store.search_matching_nodes(
        collection="Person",
        property_filter=FilterComparison(
            field="age!with$pecialchars", op="=", value=30,
        ),
    )
    assert len(results) == 2

    results = await vector_graph_store.search_matching_nodes(
        collection="Person",
        property_filter=FilterOr(
            left=FilterComparison(field="age!with$pecialchars", op="=", value=30),
            right=FilterComparison(
                field="age!with$pecialchars", op="is_null", value=None,
            ),
        ),
    )
    assert len(results) == 3

    # Should only include Alice.
    results = await vector_graph_store.search_matching_nodes(
        collection="Person",
        property_filter=FilterComparison(field="title", op="=", value="Engineer"),
    )
    assert len(results) == 1

    # Should include Alice and all Person nodes without the "title" property.
    results = await vector_graph_store.search_matching_nodes(
        collection="Person",
        property_filter=FilterOr(
            left=FilterComparison(field="title", op="=", value="Engineer"),
            right=FilterComparison(field="title", op="is_null", value=None),
        ),
    )
    assert len(results) == 3


@pytest.mark.asyncio
async def test_get_nodes(vector_graph_store):
    nodes = [
        Node(
            uid=str(uuid4()),
            properties={"name": "Node1", "time": datetime.now(tz=UTC)},
        ),
        Node(uid=str(uuid4()), properties={"name": "Node2"}),
        Node(uid=str(uuid4()), properties={"name": "Node3"}),
    ]

    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)

    fetched_nodes = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[node.uid for node in nodes],
    )
    assert len(fetched_nodes) == 3

    for fetched_node in fetched_nodes:
        assert fetched_node.uid in {node.uid for node in nodes}

    fetched_nodes = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[nodes[0].uid, str(uuid4())],
    )
    assert len(fetched_nodes) == 1


@pytest.mark.asyncio
async def test_delete_nodes(vector_graph_store):
    nodes = [Node(uid=str(uuid4())) for _ in range(6)]

    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)

    fetched = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[n.uid for n in nodes],
    )
    assert len(fetched) == 6

    # Delete from wrong collection — should not remove anything.
    await vector_graph_store.delete_nodes(
        collection="Bad",
        node_uids=[n.uid for n in nodes[:3]],
    )
    fetched = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[n.uid for n in nodes],
    )
    assert len(fetched) == 6

    await vector_graph_store.delete_nodes(
        collection="Entity",
        node_uids=[n.uid for n in nodes[:3]],
    )
    fetched = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[n.uid for n in nodes],
    )
    assert len(fetched) == 3


@pytest.mark.asyncio
async def test_delete_all_data(vector_graph_store):
    nodes = [Node(uid=str(uuid4())) for _ in range(6)]

    await vector_graph_store.add_nodes(collection="Entity", nodes=nodes)

    fetched = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[n.uid for n in nodes],
    )
    assert len(fetched) == 6

    await vector_graph_store.delete_all_data()

    fetched = await vector_graph_store.get_nodes(
        collection="Entity",
        node_uids=[n.uid for n in nodes],
    )
    assert len(fetched) == 0
