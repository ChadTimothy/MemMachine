import { useState, useEffect } from 'react';
import { Plus, Trash2, Key, Copy, Check } from 'lucide-react';
import { useApp } from '../App';
import api from '../api/client';
import type { ListApiKeyItem } from '../types';

export default function ApiKeys() {
  const { currentWorkspace } = useApp();
  const [apiKeys, setApiKeys] = useState<ListApiKeyItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [formData, setFormData] = useState({
    name: '',
    scopes: ['read'] as ('read' | 'write' | 'admin')[],
    expires_in_days: 90,
  });
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState('');
  const [newKey, setNewKey] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (currentWorkspace) {
      loadApiKeys();
    }
  }, [currentWorkspace]);

  async function loadApiKeys() {
    if (!currentWorkspace) return;
    try {
      const keys = await api.getApiKeys(currentWorkspace.workspace_id);
      setApiKeys(keys);
    } catch (e) {
      console.error('Failed to load API keys:', e);
    } finally {
      setLoading(false);
    }
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!currentWorkspace) return;
    setCreating(true);
    setError('');
    try {
      const result = await api.createApiKey(currentWorkspace.workspace_id, {
        workspace_id: currentWorkspace.workspace_id,
        name: formData.name,
        scopes: formData.scopes,
        expires_in_days: formData.expires_in_days,
      });
      setNewKey(result.secret);
      loadApiKeys();
      setShowCreate(false);
      setFormData({ name: '', scopes: ['read'], expires_in_days: 90 });
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to create API key');
    } finally {
      setCreating(false);
    }
  }

  async function handleDelete(keyHash: string) {
    if (!currentWorkspace) return;
    if (!confirm('Are you sure you want to revoke this API key?')) return;
    try {
      await api.deleteApiKey(currentWorkspace.workspace_id, keyHash);
      setApiKeys(apiKeys.filter((k) => k.key_id !== keyHash));
    } catch (e) {
      console.error('Failed to delete API key:', e);
    }
  }

  function copyKey() {
    if (newKey) {
      navigator.clipboard.writeText(newKey);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  }

  if (!currentWorkspace) {
    return (
      <div className="p-8">
        <p className="text-gray-500">Please select an organization first</p>
      </div>
    );
  }

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Access Tokens</h1>
          <p className="text-gray-500">Manage API keys for {currentWorkspace.name}</p>
        </div>
        <button
          onClick={() => setShowCreate(true)}
          className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
        >
          <Plus className="w-4 h-4" />
          Create Token
        </button>
      </div>

      {loading ? (
        <div className="animate-pulse space-y-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-20 bg-gray-100 rounded-xl" />
          ))}
        </div>
      ) : apiKeys.length === 0 ? (
        <div className="text-center py-12">
          <Key className="w-12 h-12 text-gray-300 mx-auto mb-4" />
          <p className="text-gray-500">No API keys yet</p>
        </div>
      ) : (
        <div className="space-y-3">
          {apiKeys.map((key) => (
            <div key={key.key_id} className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="font-semibold text-gray-900">{key.name}</h3>
                  <p className="text-sm text-gray-500 mt-1">
                    Created: {new Date(key.created_at).toLocaleDateString()}
                  </p>
                  {key.expires_at && (
                    <p className="text-sm text-gray-400">
                      Expires: {new Date(key.expires_at).toLocaleDateString()}
                    </p>
                  )}
                </div>
                <button
                  onClick={() => handleDelete(key.key_id)}
                  className="p-2 text-gray-400 hover:text-red-500"
                >
                  <Trash2 className="w-5 h-5" />
                </button>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {key.scopes.map((scope) => (
                  <span
                    key={scope}
                    className={`px-2 py-1 rounded-full text-xs font-medium ${
                      scope === 'admin'
                        ? 'bg-red-100 text-red-700'
                        : scope === 'write'
                        ? 'bg-blue-100 text-blue-700'
                        : 'bg-green-100 text-green-700'
                    }`}
                  >
                    {scope}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl p-6 w-full max-w-md">
            <h2 className="text-xl font-semibold mb-4">Create Access Token</h2>
            <form onSubmit={handleCreate}>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Token Name
                  </label>
                  <input
                    type="text"
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    placeholder="Production API Key"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Scopes
                  </label>
                  <div className="space-y-2">
                    {(['read', 'write', 'admin'] as const).map((scope) => (
                      <label key={scope} className="flex items-center gap-2">
                        <input
                          type="checkbox"
                          checked={formData.scopes.includes(scope)}
                          onChange={(e) => {
                            if (e.target.checked) {
                              setFormData({ ...formData, scopes: [...formData.scopes, scope] });
                            } else {
                              setFormData({
                                ...formData,
                                scopes: formData.scopes.filter((s) => s !== scope),
                              });
                            }
                          }}
                          className="rounded text-blue-600"
                        />
                        <span className="text-sm capitalize">{scope}</span>
                        <span className="text-xs text-gray-400">
                          {scope === 'read' && '- Read own memories'}
                          {scope === 'write' && '- Read/write own memories'}
                          {scope === 'admin' && '- Full workspace management'}
                        </span>
                      </label>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Expires In
                  </label>
                  <select
                    value={formData.expires_in_days}
                    onChange={(e) => setFormData({ ...formData, expires_in_days: Number(e.target.value) })}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value={30}>30 days</option>
                    <option value={90}>90 days</option>
                    <option value={365}>1 year</option>
                    <option value={0}>Never</option>
                  </select>
                </div>
                {error && <p className="text-sm text-red-500">{error}</p>}
              </div>
              <div className="flex justify-end gap-3 mt-6">
                <button
                  type="button"
                  onClick={() => setShowCreate(false)}
                  className="px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creating || formData.scopes.length === 0}
                  className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
                >
                  {creating ? 'Creating...' : 'Create'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {newKey && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl p-6 w-full max-w-md">
            <div className="text-center">
              <h2 className="text-xl font-semibold mb-2">Token Created!</h2>
              <p className="text-sm text-gray-500 mb-4">
                Copy this token now. It won't be shown again.
              </p>
            </div>
            <div className="bg-gray-50 p-3 rounded-lg mb-4">
              <code className="text-sm break-all">{newKey}</code>
            </div>
            <button
              onClick={copyKey}
              className="w-full flex items-center justify-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
            >
              {copied ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
              {copied ? 'Copied!' : 'Copy to Clipboard'}
            </button>
            <button
              onClick={() => setNewKey(null)}
              className="w-full mt-3 px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg"
            >
              I've Saved It
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
