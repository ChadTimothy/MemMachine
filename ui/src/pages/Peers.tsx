import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Plus, Trash2, Search, Users, Bot, Server } from 'lucide-react';
import { useApp } from '../App';
import api from '../api/client';
import type { Peer } from '../types';

export default function Peers() {
  const { currentWorkspace } = useApp();
  const [peers, setPeers] = useState<Peer[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [search, setSearch] = useState('');
  const [formData, setFormData] = useState({
    peer_id: '',
    name: '',
    type: 'user' as 'user' | 'agent' | 'system',
    observe_me: true,
  });
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState('');
  const [expandedPeer, setExpandedPeer] = useState<string | null>(null);

  useEffect(() => {
    if (currentWorkspace) {
      loadPeers();
    }
  }, [currentWorkspace]);

  async function loadPeers() {
    if (!currentWorkspace) return;
    try {
      const p = await api.getPeers(currentWorkspace.workspace_id);
      setPeers(p);
    } catch (e) {
      console.error('Failed to load peers:', e);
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
      const peer = await api.createPeer(currentWorkspace.workspace_id, {
        peer_id: formData.peer_id,
        name: formData.name,
        type: formData.type,
        observe_me: formData.observe_me,
      });
      setPeers([...peers, peer]);
      setShowCreate(false);
      setFormData({ peer_id: '', name: '', type: 'user', observe_me: true });
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to create peer');
    } finally {
      setCreating(false);
    }
  }

  async function handleDelete(peerId: string) {
    if (!currentWorkspace) return;
    if (!confirm('Are you sure you want to delete this participant?')) return;
    try {
      await api.deletePeer(currentWorkspace.workspace_id, peerId);
      setPeers(peers.filter((p) => p.peer_id !== peerId));
    } catch (e) {
      console.error('Failed to delete peer:', e);
    }
  }

  const filtered = peers.filter(
    (p) =>
      p.name.toLowerCase().includes(search.toLowerCase()) ||
      p.peer_id.toLowerCase().includes(search.toLowerCase())
  );

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'user': return Users;
      case 'agent': return Bot;
      default: return Server;
    }
  };

  if (!currentWorkspace) {
    return (
      <div className="p-8 text-center py-20">
        <Users className="w-12 h-12 text-gray-300 mx-auto mb-4" />
        <p className="text-gray-500 mb-4">Select an organization to view participants</p>
        <Link to="/workspaces" className="text-blue-600 hover:text-blue-700 font-medium">
          Go to Organizations
        </Link>
      </div>
    );
  }

  return (
    <div className="p-8">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Participants</h1>
          <p className="text-gray-500">Manage users and agents in {currentWorkspace.name}</p>
        </div>
        <button
          onClick={() => setShowCreate(true)}
          className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
        >
          <Plus className="w-4 h-4" />
          Add Participant
        </button>
      </div>

      <div className="mb-6">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
          <input
            type="text"
            placeholder="Search participants..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-full pl-10 pr-4 py-2 bg-white border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
        </div>
      </div>

      {loading ? (
        <div className="animate-pulse space-y-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-20 bg-gray-100 rounded-xl" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-12">
          <Users className="w-12 h-12 text-gray-300 mx-auto mb-4" />
          <p className="text-gray-500">No participants found</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {filtered.map((peer) => {
            const Icon = getTypeIcon(peer.type);
            return (
              <div
                key={peer.peer_id}
                onClick={() => setExpandedPeer(expandedPeer === peer.peer_id ? null : peer.peer_id)}
                className={`bg-white rounded-xl p-6 shadow-sm border transition-all cursor-pointer ${
                  expandedPeer === peer.peer_id
                    ? 'border-blue-500 ring-2 ring-blue-100'
                    : 'border-gray-100 hover:border-gray-200 hover:shadow-md'
                }`}
              >
                <div className="flex items-start justify-between">
                  <div className="flex items-start gap-3">
                    <div className={`w-10 h-10 rounded-full flex items-center justify-center ${
                      peer.type === 'user' ? 'bg-purple-100' :
                      peer.type === 'agent' ? 'bg-green-100' : 'bg-gray-100'
                    }`}>
                      <Icon className={`w-5 h-5 ${
                        peer.type === 'user' ? 'text-purple-600' :
                        peer.type === 'agent' ? 'text-green-600' : 'text-gray-600'
                      }`} />
                    </div>
                    <div>
                      <h3 className="font-semibold text-gray-900">{peer.name}</h3>
                      <p className="text-sm text-gray-500">{peer.peer_id}</p>
                    </div>
                  </div>
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDelete(peer.peer_id);
                    }}
                    className="p-1 text-gray-400 hover:text-red-500"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
                <div className="mt-4 flex items-center gap-2">
                  <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                    peer.type === 'user' ? 'bg-purple-100 text-purple-700' :
                    peer.type === 'agent' ? 'bg-green-100 text-green-700' :
                    'bg-gray-100 text-gray-700'
                  }`}>
                    {peer.type}
                  </span>
                  <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                    peer.observe_me ? 'bg-blue-100 text-blue-700' : 'bg-gray-100 text-gray-700'
                  }`}>
                    observe_me: {peer.observe_me ? 'on' : 'off'}
                  </span>
                </div>
                {expandedPeer === peer.peer_id && (
                  <div className="mt-4 pt-4 border-t border-gray-100 space-y-2">
                    <div className="text-sm">
                      <span className="text-gray-500">Created: </span>
                      <span className="text-gray-900">{new Date(peer.created_at).toLocaleDateString()}</span>
                    </div>
                    {peer.user_metadata && Object.keys(peer.user_metadata).length > 0 && (
                      <div className="text-sm">
                        <span className="text-gray-500">Metadata: </span>
                        <pre className="mt-1 p-2 bg-gray-50 rounded text-xs text-gray-700 overflow-x-auto">
                          {JSON.stringify(peer.user_metadata, null, 2)}
                        </pre>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {showCreate && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl p-6 w-full max-w-md">
            <h2 className="text-xl font-semibold mb-4">Add Participant</h2>
            <form onSubmit={handleCreate}>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Participant ID
                  </label>
                  <input
                    type="text"
                    value={formData.peer_id}
                    onChange={(e) =>
                      setFormData({ ...formData, peer_id: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, '') })
                    }
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    placeholder="alice_2024"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Display Name
                  </label>
                  <input
                    type="text"
                    value={formData.name}
                    onChange={(e) => setFormData({ ...formData, name: e.target.value })}
                    className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                    placeholder="Alice Smith"
                    required
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Type
                  </label>
                  <div className="flex gap-4">
                    {(['user', 'agent', 'system'] as const).map((type) => (
                      <label key={type} className="flex items-center gap-2">
                        <input
                          type="radio"
                          name="type"
                          checked={formData.type === type}
                          onChange={() => setFormData({ ...formData, type })}
                          className="text-blue-600"
                        />
                        <span className="text-sm capitalize">{type}</span>
                      </label>
                    ))}
                  </div>
                </div>
                <div>
                  <label className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={formData.observe_me}
                      onChange={(e) => setFormData({ ...formData, observe_me: e.target.checked })}
                      className="rounded text-blue-600"
                    />
                    <span className="text-sm">Store this participant's messages in memory</span>
                  </label>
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
                  disabled={creating}
                  className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
                >
                  {creating ? 'Creating...' : 'Create'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
