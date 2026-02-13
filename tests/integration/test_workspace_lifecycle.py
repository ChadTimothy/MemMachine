
import pytest
import uuid
from memmachine.workspace.workspace_manager import WorkspaceManager
from memmachine.peer.peer_manager import PeerManager
from memmachine.session import SessionManager
from memmachine.common.vector_graph_store.falkordb_vector_graph_store import (
    FalkorDBVectorGraphStoreParams,
)
from memmachine.common.configuration.episodic_config import EpisodicMemoryConf

@pytest.mark.asyncio
async def test_workspace_peer_session_lifecycle(sqlalchemy_pg_engine, falkordb_config):
    # Setup
    falkor_params = FalkorDBVectorGraphStoreParams(
        host=falkordb_config["host"],
        port=falkordb_config["port"],
        password=falkordb_config["password"],
        graph_name=f"test_graph_{uuid.uuid4().hex}"
    )
    
    workspace_manager = WorkspaceManager(falkor_params, sqlalchemy_pg_engine)
    peer_manager = PeerManager(sqlalchemy_pg_engine)
    session_manager = SessionManager(sqlalchemy_pg_engine)
    
    # 1. Create Workspace
    workspace_id = f"ws-{uuid.uuid4().hex}"
    workspace = await workspace_manager.create_workspace(
        workspace_id=workspace_id,
        name="Integration Test Workspace",
        description="Testing creation",
        config={"test": "true"}
    )
    assert workspace.workspace_id == workspace_id
    assert workspace.config == {"test": "true"}
    
    # 2. Create Peer
    peer_id = f"peer-{uuid.uuid4().hex}"
    peer = await peer_manager.create_peer(
        workspace_id=workspace_id,
        peer_id=peer_id,
        name="Test Agent",
        observe_me=True
    )
    assert peer.peer_id == peer_id
    assert peer.workspace_id == workspace_id
    
    # 3. Create Session
    session_id = f"sess-{uuid.uuid4().hex}"
    session_key = f"{workspace_id}/{session_id}"
    
    await session_manager.create_new_session(
        session_key=session_key,
        configuration={"model": "gpt-4"},
        param=EpisodicMemoryConf(session_key=session_key),
        description="Test Session",
        metadata={"user_id": "u1"}
    )
    
    # Verify Session
    info = await session_manager.get_session_info(session_key)
    assert info is not None
    assert info.description == "Test Session"
    assert info.configuration == {"model": "gpt-4"}
    assert info.user_metadata == {"user_id": "u1"}
    
    # 4. Verify STM (via SessionManager)
    await session_manager.save_short_term_memory(
        session_key, "Summary", 10, 1
    )
    stm_summary, ep_num, last_seq = await session_manager.get_short_term_memory(session_key)
    assert stm_summary == "Summary"
    assert ep_num == 1
    assert last_seq == 10

    # 5. API Key Generation (PeerManager)
    api_key, key_str = await peer_manager.create_api_key(
        workspace_id=workspace_id,
        peer_id=peer_id,
        name="Test Key"
    )
    assert api_key.workspace_id == workspace_id
    
    # Validate Key
    validated_key = await peer_manager.validate_api_key(key_str)
    assert validated_key is not None
    assert validated_key.key_id == api_key.key_id
    
    # Cleanup
    await session_manager.delete_session(session_key)
    await peer_manager.delete_peer(workspace_id, peer_id)
    # Workspace deletion - requires care with FKs if not cascading, but we'll try API
    await workspace_manager.delete_workspace(workspace_id)
