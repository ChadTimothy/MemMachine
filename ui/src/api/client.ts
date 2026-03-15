import type {
  Workspace,
  Peer,
  Session,
  SearchResult,
  CreateWorkspaceRequest,
  CreatePeerRequest,
  CreateSessionRequest,
  CreateApiKeyRequest,
  CreateApiKeyResponse,
  AddMemoryRequest,
  SearchMemoryRequest,
  ListApiKeyItem,
} from '../types';

const API_BASE = import.meta.env.VITE_API_BASE || '';

class ApiClient {
  private baseUrl: string;
  private apiKey: string | null = null;

  constructor(baseUrl: string = API_BASE) {
    this.baseUrl = baseUrl;
  }

  setApiKey(key: string) {
    this.apiKey = key;
  }

  getApiKey() {
    return this.apiKey;
  }

  private async request<T>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers as Record<string, string>),
    };

    if (this.apiKey) {
      headers['Authorization'] = `Bearer ${this.apiKey}`;
    }

    const response = await fetch(`${this.baseUrl}${endpoint}`, {
      ...options,
      headers,
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.detail || `HTTP ${response.status}`);
    }

    if (response.status === 204) {
      return {} as T;
    }

    return response.json();
  }

  // Workspaces
  async getWorkspaces(): Promise<Workspace[]> {
    return this.request('/api/v2/workspaces');
  }

  async getWorkspace(workspaceId: string): Promise<Workspace> {
    return this.request(`/api/v2/workspaces/${workspaceId}`);
  }

  async createWorkspace(data: CreateWorkspaceRequest): Promise<Workspace> {
    return this.request('/api/v2/workspaces', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async deleteWorkspace(workspaceId: string): Promise<void> {
    return this.request(`/api/v2/workspaces/${workspaceId}`, {
      method: 'DELETE',
    });
  }

  // Peers
  async getPeers(workspaceId: string): Promise<Peer[]> {
    return this.request(`/api/v2/workspaces/${workspaceId}/peers`);
  }

  async getPeer(workspaceId: string, peerId: string): Promise<Peer> {
    return this.request(`/api/v2/workspaces/${workspaceId}/peers/${peerId}`);
  }

  async createPeer(workspaceId: string, data: CreatePeerRequest): Promise<Peer> {
    return this.request(`/api/v2/workspaces/${workspaceId}/peers`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async deletePeer(workspaceId: string, peerId: string): Promise<void> {
    return this.request(`/api/v2/workspaces/${workspaceId}/peers/${peerId}`, {
      method: 'DELETE',
    });
  }

  // Sessions
  async getSessions(workspaceId: string): Promise<Session[]> {
    return this.request(`/api/v2/workspaces/${workspaceId}/sessions`);
  }

  async getSession(workspaceId: string, sessionId: string): Promise<Session> {
    return this.request(`/api/v2/workspaces/${workspaceId}/sessions/${sessionId}`);
  }

  async createSession(workspaceId: string, data: CreateSessionRequest): Promise<Session> {
    return this.request(`/api/v2/workspaces/${workspaceId}/sessions`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  async deleteSession(workspaceId: string, sessionId: string): Promise<void> {
    return this.request(`/api/v2/workspaces/${workspaceId}/sessions/${sessionId}`, {
      method: 'DELETE',
    });
  }

  // Search (workspace-scoped)
  async searchMemories(workspaceId: string, data: SearchMemoryRequest): Promise<SearchResult> {
    return this.request(`/api/v2/workspaces/${workspaceId}/memories/search`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  // Add memory (workspace-scoped)
  async addMemory(workspaceId: string, data: AddMemoryRequest): Promise<unknown> {
    return this.request(`/api/v2/workspaces/${workspaceId}/memories/add`, {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }

  // API Keys
  async getApiKeys(workspaceId: string): Promise<ListApiKeyItem[]> {
    return this.request(`/api/v2/auth/keys?workspace_id=${workspaceId}`);
  }

  async createApiKey(workspaceId: string, data: CreateApiKeyRequest): Promise<CreateApiKeyResponse> {
    return this.request('/api/v2/auth/keys', {
      method: 'POST',
      body: JSON.stringify({ workspace_id: workspaceId, ...data }),
    });
  }

  async deleteApiKey(workspaceId: string, keyId: string): Promise<void> {
    return this.request('/api/v2/auth/keys/revoke', {
      method: 'POST',
      body: JSON.stringify({ key_id: keyId, workspace_id: workspaceId }),
    });
  }

  // Health
  async healthCheck(): Promise<{ status: string; service: string; version: string }> {
    return this.request('/api/v2/health');
  }

  // Auth
  async createMasterKey(data: { name: string }): Promise<{ key: string }> {
    return this.request('/api/v2/auth/keys', {
      method: 'POST',
      body: JSON.stringify(data),
    });
  }
}

export const api = new ApiClient();
export default api;
