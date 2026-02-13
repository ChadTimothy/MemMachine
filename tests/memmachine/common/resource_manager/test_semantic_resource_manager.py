
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from memmachine.common.configuration import PromptConf, SemanticMemoryConf
from memmachine.common.episode_store import EpisodeStorage
from memmachine.common.resource_manager import CommonResourceManager
from memmachine.common.resource_manager.database_manager import DatabaseManager
from memmachine.common.resource_manager.semantic_manager import SemanticResourceManager
from memmachine.semantic_memory.storage.falkordb_semantic_storage import FalkorDBSemanticStorage
from memmachine.semantic_memory.storage.sqlalchemy_pgvector_semantic import SqlAlchemyPgVectorSemanticStorage

@pytest.fixture
def mock_resource_manager():
    rm = MagicMock(spec=CommonResourceManager)
    db_manager = MagicMock(spec=DatabaseManager)
    rm.database_manager = db_manager
    
    # Create configuration mock
    conf_mock = MagicMock()
    # Need to simulate dictionary behavior or object attribute access depending on usage
    conf_mock.falkordb_confs = {"falkordb-prod": MagicMock()}
    conf_mock.relational_db_confs = {"postgres-prod": MagicMock()}
    
    db_manager.conf = conf_mock
    return rm

@pytest.fixture
def mock_episode_storage():
    return MagicMock(spec=EpisodeStorage)

@pytest.mark.asyncio
async def test_get_semantic_storage_falkordb(mock_resource_manager, mock_episode_storage):
    semantic_conf = SemanticMemoryConf(
        llm_model="gpt-4",
        embedding_model="text-embedding-3-small",
        database="falkordb-prod",
        config_database="postgres-prod"
    )
    prompt_conf = PromptConf()
    
    manager = SemanticResourceManager(
        semantic_conf=semantic_conf,
        prompt_conf=prompt_conf,
        resource_manager=mock_resource_manager,
        episode_storage=mock_episode_storage
    )
    
    mock_store = AsyncMock()
    mock_resource_manager.get_vector_graph_store.return_value = mock_store
    
    storage = await manager.get_semantic_storage()
    
    assert isinstance(storage, FalkorDBSemanticStorage)
    mock_resource_manager.get_vector_graph_store.assert_called_with("falkordb-prod")

@pytest.mark.asyncio
async def test_get_semantic_storage_relational(mock_resource_manager, mock_episode_storage):
    semantic_conf = SemanticMemoryConf(
        llm_model="gpt-4",
        embedding_model="text-embedding-3-small",
        database="postgres-prod",
        config_database="postgres-prod"
    )
    prompt_conf = PromptConf()
    
    manager = SemanticResourceManager(
        semantic_conf=semantic_conf,
        prompt_conf=prompt_conf,
        resource_manager=mock_resource_manager,
        episode_storage=mock_episode_storage
    )
    
    mock_engine = AsyncMock()
    mock_resource_manager.get_sql_engine.return_value = mock_engine
    
    # Mock startup method on storage class to avoid actual DB calls
    with patch.object(SqlAlchemyPgVectorSemanticStorage, "startup", return_value=None):
        storage = await manager.get_semantic_storage()
    
    assert isinstance(storage, SqlAlchemyPgVectorSemanticStorage)
    mock_resource_manager.get_sql_engine.assert_called_with("postgres-prod", validate=True)
