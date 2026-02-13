"""Shared fixtures for end-to-end entry point integration tests with REAL OpenAI."""

import os
import shutil
import subprocess
from pathlib import Path

# Disable testcontainers Reaper to avoid port 8080 issues
os.environ["TESTCONTAINERS_RYUK_DISABLED"] = "true"

import httpx
import pytest
import pytest_asyncio

from memmachine.common.configuration import (
    Configuration,
    EpisodeStoreConf,
    LogConf,
    ResourcesConf,
    SemanticMemoryConf,
    ServerConf,
    SessionManagerConf,
)
from memmachine.common.configuration.database_conf import (
    DatabasesConf,
    FalkorDBConf,
    SqlAlchemyConf,
)
from memmachine.common.configuration.embedder_conf import (
    EmbeddersConf,
    OpenAIEmbedderConf,
)
from memmachine.common.configuration.episodic_config import (
    EpisodicMemoryConfPartial,
    LongTermMemoryConfPartial,
    ShortTermMemoryConfPartial,
)
from memmachine.common.configuration.language_model_conf import (
    LanguageModelsConf,
    OpenAIResponsesLanguageModelConf,
)
from memmachine.common.configuration.reranker_conf import (
    BM25RerankerConf,
    RerankersConf,
)
from memmachine.common.resource_manager.resource_manager import ResourceManagerImpl
from memmachine.main.memmachine import MemMachine
from memmachine.server.app import MemMachineAPI

pytestmark = pytest.mark.integration


def is_docker_available() -> bool:
    """Check if Docker daemon is running and accessible."""
    if not shutil.which("docker"):
        return False
    try:
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            timeout=5,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    else:
        return result.returncode == 0


@pytest_asyncio.fixture(scope="session")
async def pg_server():
    """Postgres server connection details."""
    if not is_docker_available():
        pytest.skip("Docker is not available")
    
    yield {
        "host": "localhost",
        "port": 5432,
        "user": "test",
        "password": "test",
        "database": "test",
    }


@pytest_asyncio.fixture(scope="session")
async def falkordb_server():
    """FalkorDB server connection details."""
    if not is_docker_available():
        pytest.skip("Docker is not available")
    
    yield {
        "host": "localhost",
        "port": 6379,
    }


@pytest_asyncio.fixture(scope="session")
async def config(pg_server, falkordb_server):
    """Build Configuration with REAL OpenAI - NO FAKE EMBEDDERS."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        pytest.skip("OPENAI_API_KEY environment variable not set")
    
    # Database configurations
    pg_conf = SqlAlchemyConf(
        dialect="postgresql",
        driver="asyncpg",
        host=pg_server["host"],
        port=pg_server["port"],
        user=pg_server["user"],
        password=pg_server["password"],
        db_name=pg_server["database"],
    )

    falkordb_conf = FalkorDBConf(
        host=falkordb_server["host"],
        port=falkordb_server["port"],
        password="",
        graph_name="memmachine_integration_test",
        force_exact_similarity_search=True,
        range_index_creation_threshold=0,
        vector_index_creation_threshold=0,
    )

    databases_conf = DatabasesConf(
        neo4j_confs={},
        falkordb_confs={"test_falkordb": falkordb_conf},
        relational_db_confs={"test_pg": pg_conf},
    )

    # REAL OpenAI embedder
    openai_embedder_conf = OpenAIEmbedderConf(
        model="text-embedding-3-small",
        api_key=api_key,
        dimensions=1536,
        max_input_length=2048,
    )
    embedders_conf = EmbeddersConf(
        openai={"openai_embedder": openai_embedder_conf}
    )

    # REAL OpenAI language model
    openai_llm_conf = OpenAIResponsesLanguageModelConf(
        model="gpt-4o-mini",
        api_key=api_key,
    )
    language_models_conf = LanguageModelsConf(
        openai_responses_language_model_confs={"openai_model": openai_llm_conf}
    )

    # BM25 reranker (no API key needed, works locally)
    bm25_conf = BM25RerankerConf()
    rerankers_conf = RerankersConf(bm25={"bm25_reranker": bm25_conf})
    # Register reranker IDs
    rerankers_conf._saved_reranker_ids.add("bm25_reranker")

    resources_conf = ResourcesConf(
        embedders=embedders_conf,
        language_models=language_models_conf,
        rerankers=rerankers_conf,
        databases=databases_conf,
    )

    # FULL episodic memory with OpenAI
    ltm_conf = LongTermMemoryConfPartial(
        embedder="openai_embedder",
        reranker="bm25_reranker",
        vector_graph_store="test_falkordb",
    )

    stm_conf = ShortTermMemoryConfPartial(
        llm_model="openai_model",
        message_capacity=100,
    )

    episodic_conf = EpisodicMemoryConfPartial(
        enabled=True,
        long_term_memory=ltm_conf,
        short_term_memory=stm_conf,
        short_term_memory_enabled=True,
    )

    # FULL semantic memory with OpenAI
    semantic_conf = SemanticMemoryConf(
        enabled=True,
        llm_model="openai_model",
        embedding_model="openai_embedder",
        database="test_pg",
        config_database="test_pg",
    )

    session_manager_conf = SessionManagerConf(database="test_pg")
    episode_store_conf = EpisodeStoreConf(database="test_pg")
    logging_conf = LogConf(level="WARNING")
    server_conf = ServerConf(host="127.0.0.1", port=8080)

    configuration = Configuration(
        episodic_memory=episodic_conf,
        semantic_memory=semantic_conf,
        logging=logging_conf,
        session_manager=session_manager_conf,
        resources=resources_conf,
        episode_store=episode_store_conf,
        server=server_conf,
    )

    yield configuration


@pytest_asyncio.fixture(scope="session")
async def memmachine(config):
    """Create and start MemMachine with REAL OpenAI."""
    resource_mgr = ResourceManagerImpl(config)
    
    mm = MemMachine(config, resource_mgr)
    await mm.start()
    yield mm
    await mm.stop()


@pytest.fixture(scope="session")
def app(memmachine):
    """Create FastAPI app with MemMachine."""
    test_app = MemMachineAPI(with_config_api=True)
    test_app.state.mem_machine = memmachine
    return test_app


@pytest_asyncio.fixture(scope="session")
async def client(app):
    """Create HTTP client."""
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as c:
        yield c


@pytest.fixture(scope="session")
def semantic_client(client):
    """Alias for client fixture (semantic memory tests use same client)."""
    return client


@pytest.fixture(scope="session")
def server_url():
    """Start a live server in subprocess for SDK tests and return its URL."""
    import socket
    import subprocess
    import sys
    import time
    
    def get_free_port():
        """Get a free port on localhost."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            s.listen(1)
            port = s.getsockname()[1]
        return port
    
    port = get_free_port()
    url = f"http://127.0.0.1:{port}"
    
    # Start server in subprocess (avoids event loop conflicts)
    server_script = Path(__file__).parent / "test_server_runner.py"
    process = subprocess.Popen(
        [sys.executable, str(server_script), str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent.parent / "src")},
    )
    
    # Wait for server to start
    time.sleep(5)
    
    yield url
    
    # Cleanup
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
