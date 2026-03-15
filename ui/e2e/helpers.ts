import { Page } from '@playwright/test';

// The mock API key used across tests
export const TEST_API_KEY = 'mm_test_key_for_e2e';

// Login by setting localStorage and navigating
export async function login(page: Page) {
  await page.goto('/');
  // The app checks localStorage for 'apiKey'
  await page.evaluate((key) => {
    localStorage.setItem('apiKey', key);
  }, TEST_API_KEY);
  await page.goto('/');
}

// Helper to mock API responses
export function mockApi(page: Page) {
  return {
    async mockHealthCheck() {
      await page.route('**/api/v2/health', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ status: 'healthy', service: 'memmachine', version: '2.0.0' }),
        })
      );
    },

    async mockValidateKey(valid = true) {
      await page.route('**/api/v2/auth/keys/validate', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            valid,
            key_id: valid ? 'key_123' : undefined,
            workspace_id: valid ? 'ws_test' : undefined,
            peer_id: valid ? 'peer_test' : undefined,
            scopes: valid ? ['read', 'write', 'admin'] : undefined,
          }),
        })
      );
    },

    async mockWorkspaces(workspaces = [
      { workspace_id: 'ws_test', name: 'Test Workspace', description: 'A test workspace', config: {}, created_at: '2025-01-01T00:00:00Z', updated_at: '2025-01-01T00:00:00Z' },
    ]) {
      await page.route('**/api/v2/workspaces', (route) => {
        if (route.request().method() === 'GET') {
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify(workspaces),
          });
        }
        // POST = create workspace
        return route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({
            workspace_id: 'ws_new',
            name: 'New Workspace',
            description: '',
            config: {},
            created_at: '2025-01-01T00:00:00Z',
            updated_at: '2025-01-01T00:00:00Z',
          }),
        });
      });
    },

    async mockWorkspace(workspace = {
      workspace_id: 'ws_test', name: 'Test Workspace', description: 'A test workspace', config: {}, created_at: '2025-01-01T00:00:00Z', updated_at: '2025-01-01T00:00:00Z',
    }) {
      await page.route('**/api/v2/workspaces/ws_test', (route) => {
        if (route.request().method() === 'GET') {
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify(workspace),
          });
        }
        // DELETE
        return route.fulfill({ status: 204 });
      });
    },

    async mockPeers(peers = [
      { workspace_id: 'ws_test', peer_id: 'peer_1', type: 'user', name: 'Test User', observe_me: true, created_at: '2025-01-01T00:00:00Z', user_metadata: {} },
      { workspace_id: 'ws_test', peer_id: 'peer_2', type: 'agent', name: 'Test Agent', observe_me: false, created_at: '2025-01-01T00:00:00Z', user_metadata: {} },
    ]) {
      await page.route('**/api/v2/workspaces/*/peers', (route) => {
        if (route.request().method() === 'GET') {
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify(peers),
          });
        }
        // POST = create peer
        return route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({
            workspace_id: 'ws_test',
            peer_id: 'peer_new',
            type: 'user',
            name: 'New Peer',
            observe_me: true,
            created_at: '2025-01-01T00:00:00Z',
            user_metadata: {},
          }),
        });
      });
    },

    async mockSessions(sessions = [
      { workspace_id: 'ws_test', session_id: 'sess_1', description: 'First session', user_metadata: {}, created_at: '2025-01-01T00:00:00Z', updated_at: '2025-01-01T00:00:00Z' },
      { workspace_id: 'ws_test', session_id: 'sess_2', description: 'Second session', user_metadata: { topic: 'testing' }, created_at: '2025-01-02T00:00:00Z', updated_at: '2025-01-02T00:00:00Z' },
    ]) {
      await page.route('**/api/v2/workspaces/*/sessions', (route) => {
        if (route.request().method() === 'GET') {
          return route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify(sessions),
          });
        }
        // POST = create session
        return route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({
            workspace_id: 'ws_test',
            session_id: 'sess_new',
            description: 'New session',
            user_metadata: {},
            created_at: '2025-01-03T00:00:00Z',
            updated_at: '2025-01-03T00:00:00Z',
          }),
        });
      });
    },

    async mockSession(session = {
      workspace_id: 'ws_test', session_id: 'sess_1', description: 'First session', user_metadata: { topic: 'testing' }, created_at: '2025-01-01T00:00:00Z', updated_at: '2025-01-01T00:00:00Z',
    }) {
      await page.route('**/api/v2/workspaces/*/sessions/sess_1', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(session),
        })
      );
    },

    async mockApiKeys(keys = [
      { key_id: 'key_1', workspace_id: 'ws_test', peer_id: null, name: 'Production Key', scopes: ['read', 'write'], created_at: '2025-01-01T00:00:00Z', expires_at: '2025-07-01T00:00:00Z', last_used_at: null },
    ]) {
      await page.route('**/api/v2/auth/keys?workspace_id=*', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(keys),
        })
      );
    },

    async mockCreateApiKey() {
      await page.route('**/api/v2/auth/keys', (route) => {
        if (route.request().method() === 'POST') {
          return route.fulfill({
            status: 201,
            contentType: 'application/json',
            body: JSON.stringify({
              key_id: 'key_new',
              secret: 'mm_test_new_secret_key_abc123',
              workspace_id: 'ws_test',
              peer_id: null,
              scopes: ['read'],
            }),
          });
        }
        return route.continue();
      });
    },

    async mockRevokeApiKey() {
      await page.route('**/api/v2/auth/keys/revoke', (route) =>
        route.fulfill({ status: 204 })
      );
    },

    async mockSearchMemories(result = {
      episodic: {
        episodes: [
          { uid: 'ep_1', content: 'Test episodic memory', producer_id: 'peer_1', producer_role: 'user', session_id: 'sess_1', created_at: '2025-01-01T00:00:00Z', score: 0.95 },
        ],
      },
      semantic: {
        features: [
          { feature_id: 'feat_1', set_id: 'set_1', category: 'preferences', tag: null, feature_name: 'Color preference', value: 'Blue', citations: [], metadata: {} },
        ],
      },
    }) {
      await page.route('**/api/v2/workspaces/*/memories/search', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(result),
        })
      );
    },

    async mockAddMemory() {
      await page.route('**/api/v2/workspaces/*/memories/add', (route) =>
        route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({ status: 'success' }),
        })
      );
    },

    // Setup all common mocks for authenticated pages
    async setupAll() {
      await this.mockHealthCheck();
      await this.mockWorkspaces();
      await this.mockWorkspace();
      await this.mockPeers();
      await this.mockSessions();
      await this.mockApiKeys();
    },
  };
}
