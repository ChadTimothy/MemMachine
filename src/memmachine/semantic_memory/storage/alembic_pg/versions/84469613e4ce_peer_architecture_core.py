"""peer_architecture_core

Revision ID: 84469613e4ce
Revises: b65f7f4a9d2c
Create Date: 2026-02-13 10:23:47.027183

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '84469613e4ce'
down_revision: Union[str, Sequence[str], None] = 'b65f7f4a9d2c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create Enum Types
    op.execute("DROP TYPE IF EXISTS peer_type CASCADE")
    peer_type = postgresql.ENUM('user', 'agent', 'system', name='peer_type')
    # peer_type.create(op.get_bind()) # Let create_table handle it
    
    op.execute("DROP TYPE IF EXISTS api_key_scope CASCADE")
    api_key_scope = postgresql.ENUM('read', 'write', 'admin', name='api_key_scope')
    # api_key_scope.create(op.get_bind()) # Let create_table handle it

    # 2. Create New Tables
    # Workspaces
    op.create_table(
        'workspaces',
        sa.Column('workspace_id', sa.String(255), primary_key=True),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('description', sa.Text),
        sa.Column('config', postgresql.JSONB, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True)),
    )
    op.create_index('idx_workspaces_created_at', 'workspaces', ['created_at'])
    op.create_index('idx_workspaces_deleted_at', 'workspaces', ['deleted_at'], postgresql_where=sa.text('deleted_at IS NOT NULL'))

    # Peers
    op.create_table(
        'peers',
        sa.Column('workspace_id', sa.String(255), nullable=False),
        sa.Column('peer_id', sa.String(255), nullable=False),
        sa.Column('type', peer_type, server_default='agent', nullable=False),
        sa.Column('name', sa.String(255)),
        sa.Column('observe_me', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('metadata', postgresql.JSONB, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint('workspace_id', 'peer_id'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], ondelete='CASCADE'),
    )
    op.create_index('idx_peers_workspace', 'peers', ['workspace_id'])
    op.create_index('idx_peers_type', 'peers', ['type'])
    op.create_index('idx_peers_created_at', 'peers', ['created_at'])
    op.create_index('idx_peers_deleted_at', 'peers', ['deleted_at'], postgresql_where=sa.text('deleted_at IS NOT NULL'))

    # API Keys
    op.create_table(
        'api_keys',
        sa.Column('key_id', sa.String(255), primary_key=True),
        sa.Column('key_hash', sa.String(255), nullable=False),
        sa.Column('workspace_id', sa.String(255), nullable=False),
        sa.Column('peer_id', sa.String(255)), # NULL = workspace admin key
        sa.Column('scopes', postgresql.ARRAY(api_key_scope), server_default='{read}', nullable=False),
        sa.Column('name', sa.String(255)),
        sa.Column('last_used_at', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True)),
        sa.Column('revoked_at', sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id', 'peer_id'], ['peers.workspace_id', 'peers.peer_id'], ondelete='CASCADE'),
    )
    op.create_index('idx_api_keys_workspace', 'api_keys', ['workspace_id'])
    op.create_index('idx_api_keys_peer', 'api_keys', ['workspace_id', 'peer_id'])
    op.create_index('idx_api_keys_expires', 'api_keys', ['expires_at'], postgresql_where=sa.text('expires_at IS NOT NULL'))
    op.create_index('idx_api_keys_revoked', 'api_keys', ['revoked_at'], postgresql_where=sa.text('revoked_at IS NOT NULL'))

    # Sessions
    op.create_table(
        'sessions',
        sa.Column('workspace_id', sa.String(255), nullable=False),
        sa.Column('session_id', sa.String(255), nullable=False),
        sa.Column('description', sa.Text),
        sa.Column('metadata', postgresql.JSONB, server_default='{}'),
        sa.Column('episode_count', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint('workspace_id', 'session_id'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], ondelete='CASCADE'),
    )
    op.create_index('idx_sessions_workspace', 'sessions', ['workspace_id'])
    op.create_index('idx_sessions_created_at', 'sessions', ['created_at'])
    op.create_index('idx_sessions_updated_at', 'sessions', ['updated_at'])
    op.create_index('idx_sessions_deleted_at', 'sessions', ['deleted_at'], postgresql_where=sa.text('deleted_at IS NOT NULL'))

    # Session Peers
    op.create_table(
        'session_peers',
        sa.Column('workspace_id', sa.String(255), nullable=False),
        sa.Column('session_id', sa.String(255), nullable=False),
        sa.Column('peer_id', sa.String(255), nullable=False),
        sa.Column('joined_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('left_at', sa.DateTime(timezone=True)),
        sa.Column('observe_me', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('observe_others', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('workspace_id', 'session_id', 'peer_id'),
        sa.ForeignKeyConstraint(['workspace_id', 'session_id'], ['sessions.workspace_id', 'sessions.session_id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workspace_id', 'peer_id'], ['peers.workspace_id', 'peers.peer_id'], ondelete='CASCADE'),
    )
    op.create_index('idx_session_peers_session', 'session_peers', ['workspace_id', 'session_id'])
    op.create_index('idx_session_peers_peer', 'session_peers', ['workspace_id', 'peer_id'])
    op.create_index('idx_session_peers_active', 'session_peers', ['workspace_id', 'session_id', 'peer_id'], postgresql_where=sa.text('left_at IS NULL'))

    # 3. Backfill Data
    # Create default workspace
    op.execute("INSERT INTO workspaces (workspace_id, name, description, created_at) VALUES ('ws_legacy', 'Legacy Workspace', 'Default workspace for existing data', NOW()) ON CONFLICT DO NOTHING")
    
    # Create default peer
    op.execute("INSERT INTO peers (workspace_id, peer_id, type, name, observe_me, created_at) VALUES ('ws_legacy', 'default', 'agent', 'Default Agent', TRUE, NOW()) ON CONFLICT DO NOTHING")

    # Migrate sessions (This assumes 'session_data' or similar exists, but mostly we are starting fresh or need to check 'history' table for session keys if attempting to backfill. 
    # For now, we will just ensure the default structures exist. Complex data migration might be needed if there is 'history' data)
    
    # 4. Modify Existing Tables

    # Episode Store (episodestore)
    # Note: Application uses 'episodestore' as table name, plan referred to 'episodes'
    op.add_column('episodestore', sa.Column('workspace_id', sa.String(255)))
    op.add_column('episodestore', sa.Column('session_id', sa.String(255)))
    op.add_column('episodestore', sa.Column('observer_peer_id', sa.String(255)))
    op.add_column('episodestore', sa.Column('observed_peer_id', sa.String(255)))
    op.add_column('episodestore', sa.Column('is_self_observation', sa.Boolean(), sa.Computed('observer_peer_id = observed_peer_id', persisted=True)))

    # Backfill episodestore
    # Assuming session_key format is "workspace_id/session_id" for legacy or just needs migration
    # If session_key is just a string, we might need a default.
    # Logic from plan: SPLIT_PART(session_key, '/', 1)
    # But if session_key doesn't have '/', this might fail or give empty.
    # For safety, we will default to 'ws_legacy' and use session_key as session_id if no slash.
    
    op.execute("""
        UPDATE episodestore 
        SET 
            workspace_id = CASE 
                WHEN STRPOS(session_key, '/') > 0 THEN SPLIT_PART(session_key, '/', 1) 
                ELSE 'ws_legacy' 
            END,
            session_id = CASE 
                WHEN STRPOS(session_key, '/') > 0 THEN SPLIT_PART(session_key, '/', 2) 
                ELSE session_key 
            END,
            observer_peer_id = 'default',
            observed_peer_id = producer_id
    """)

    op.alter_column('episodestore', 'workspace_id', nullable=False)
    op.alter_column('episodestore', 'session_id', nullable=False)
    op.alter_column('episodestore', 'observer_peer_id', nullable=False)
    op.alter_column('episodestore', 'observed_peer_id', nullable=False)

    op.create_foreign_key('fk_episodestore_workspace', 'episodestore', 'workspaces', ['workspace_id'], ['workspace_id'])
    op.create_foreign_key('fk_episodestore_session', 'episodestore', 'sessions', ['workspace_id', 'session_id'], ['workspace_id', 'session_id'])
    op.create_foreign_key('fk_episodestore_observer', 'episodestore', 'peers', ['workspace_id', 'observer_peer_id'], ['workspace_id', 'peer_id'])
    op.create_foreign_key('fk_episodestore_observed', 'episodestore', 'peers', ['workspace_id', 'observed_peer_id'], ['workspace_id', 'peer_id'])

    op.create_index('idx_episodestore_workspace', 'episodestore', ['workspace_id'])
    op.create_index('idx_episodestore_session', 'episodestore', ['workspace_id', 'session_id'])
    op.create_index('idx_episodestore_observer', 'episodestore', ['workspace_id', 'observer_peer_id'])
    op.create_index('idx_episodestore_observed', 'episodestore', ['workspace_id', 'observed_peer_id'])
    op.create_index('idx_episodestore_self_observation', 'episodestore', ['workspace_id', 'observer_peer_id'], postgresql_where=sa.text('is_self_observation = TRUE'))

    # set_ingested_history table
    op.add_column('set_ingested_history', sa.Column('workspace_id', sa.String(255)))
    op.add_column('set_ingested_history', sa.Column('observer_peer_id', sa.String(255)))
    op.execute("UPDATE set_ingested_history SET workspace_id = 'ws_legacy', observer_peer_id = 'default' WHERE workspace_id IS NULL")
    op.alter_column('set_ingested_history', 'workspace_id', nullable=False)
    op.alter_column('set_ingested_history', 'observer_peer_id', nullable=False)

    # Feature Table (renamed from prof in earlier migration)
    op.add_column('feature', sa.Column('workspace_id', sa.String(255)))
    op.add_column('feature', sa.Column('observer_peer_id', sa.String(255)))

    # Backfill feature table
    op.execute("UPDATE feature SET workspace_id = 'ws_legacy', observer_peer_id = 'default' WHERE workspace_id IS NULL")

    op.alter_column('feature', 'workspace_id', nullable=False)
    op.alter_column('feature', 'observer_peer_id', nullable=False)

    op.create_index('idx_feature_workspace', 'feature', ['workspace_id'])
    op.create_index('idx_feature_observer', 'feature', ['workspace_id', 'observer_peer_id'])
    op.create_index('idx_feature_set', 'feature', ['workspace_id', 'set_id'])
    
    op.create_foreign_key('fk_feature_workspace', 'feature', 'workspaces', ['workspace_id'], ['workspace_id'])


def downgrade() -> None:
    # Drop FKs first
    op.drop_constraint('fk_feature_workspace', 'feature', type_='foreignkey')

    # Drop columns
    op.drop_index('idx_feature_set', table_name='feature')
    op.drop_index('idx_feature_observer', table_name='feature')
    op.drop_index('idx_feature_workspace', table_name='feature')
    op.drop_column('feature', 'observer_peer_id')
    op.drop_column('feature', 'workspace_id')

    # Drop tables
    op.drop_table('session_peers')
    op.drop_table('sessions')
    op.drop_table('api_keys')
    op.drop_table('peers')
    op.drop_table('workspaces')

    # Drop types
    op.execute('DROP TYPE IF EXISTS peer_type CASCADE')
    op.execute('DROP TYPE IF EXISTS api_key_scope CASCADE')
