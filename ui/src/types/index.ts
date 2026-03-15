export interface Workspace {
  workspace_id: string;
  name: string;
  description: string | null;
  config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface Peer {
  workspace_id: string;
  peer_id: string;
  type: 'user' | 'agent' | 'system';
  name: string;
  observe_me: boolean;
  created_at: string;
  metadata?: Record<string, unknown>;
  user_metadata?: Record<string, unknown>;
}

export interface Session {
  workspace_id: string;
  session_id: string;
  description: string | null;
  created_at: string;
  updated_at: string;
  user_metadata: Record<string, unknown>;
}

export interface SearchResult {
  episodic?: {
    episodes: {
      uid: string;
      content: string;
      producer_id: string;
      producer_role: string;
      session_id: string;
      created_at: string;
      score?: number;
    }[];
  };
  semantic?: {
    features: SemanticFeature[];
  };
}

export interface SemanticFeature {
  feature_id: string;
  set_id: string;
  category: string;
  tag: string | null;
  feature_name: string;
  value: string;
  citations?: string[];
  metadata?: Record<string, unknown>;
}

export interface ApiKey {
  key_id: string;
  name: string;
  scopes: string[];
  peer_id: string | null;
  workspace_id: string;
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
}

export interface CreateWorkspaceRequest {
  workspace_id: string;
  name: string;
  description?: string;
  config?: Record<string, unknown>;
}

export interface CreatePeerRequest {
  peer_id: string;
  type: 'user' | 'agent' | 'system';
  name: string;
  observe_me?: boolean;
  metadata?: Record<string, unknown>;
}

export interface CreateSessionRequest {
  session_id: string;
  description?: string;
  peer_ids?: string[];
}

export interface CreateApiKeyRequest {
  workspace_id: string;
  name: string;
  scopes: ('read' | 'write' | 'admin')[];
  peer_id?: string;
  expires_in_days?: number;
}

export interface CreateApiKeyResponse {
  key_id: string;
  secret: string;
  workspace_id: string;
  peer_id: string | null;
  scopes: string[];
}

export interface ValidateApiKeyResponse {
  valid: boolean;
  key_id?: string;
  workspace_id?: string;
  peer_id?: string;
  scopes?: string[];
}

export interface AddMemoryRequest {
  content: string;
  session_id?: string;
  peer_id?: string;
  role?: string;
  metadata?: Record<string, unknown>;
}

export interface SearchMemoryRequest {
  query: string;
  session_ids?: string[];
  top_k?: number;
  expand_context?: boolean;
  score_threshold?: number;
  filters?: Record<string, unknown>;
}

export interface ListApiKeyItem {
  key_id: string;
  workspace_id: string;
  peer_id: string | null;
  name: string;
  scopes: string[];
  created_at: string;
  expires_at: string | null;
  last_used_at: string | null;
}
