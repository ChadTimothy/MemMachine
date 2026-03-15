import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { Building2, Users, MessageSquare, ArrowLeft, Settings } from 'lucide-react';
import { useApp } from '../App';
import api from '../api/client';
import type { Workspace, Session, Peer } from '../types';

export default function WorkspaceDetail() {
  const { id } = useParams<{ id: string }>();
  const { setCurrentWorkspace } = useApp();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [peers, setPeers] = useState<Peer[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<'overview' | 'sessions' | 'participants'>('overview');

  useEffect(() => {
    if (!id) return;
    loadData();
  }, [id]);

  async function loadData() {
    if (!id) return;
    try {
      const [ws, s, p] = await Promise.all([
        api.getWorkspace(id),
        api.getSessions(id).catch(() => []),
        api.getPeers(id).catch(() => []),
      ]);
      setWorkspace(ws);
      setSessions(s);
      setPeers(p);
      setCurrentWorkspace(ws);
    } catch (e) {
      console.error('Failed to load workspace:', e);
    } finally {
      setLoading(false);
    }
  }

  if (loading) {
    return (
      <div className="p-8">
        <div className="animate-pulse space-y-4">
          <div className="h-8 w-48 bg-gray-100 rounded" />
          <div className="h-64 bg-gray-100 rounded-xl" />
        </div>
      </div>
    );
  }

  if (!workspace) {
    return (
      <div className="p-8">
        <p className="text-gray-500">Workspace not found</p>
      </div>
    );
  }

  return (
    <div className="p-8">
      <div className="mb-6">
        <Link to="/workspaces" className="inline-flex items-center gap-2 text-gray-500 hover:text-gray-700">
          <ArrowLeft className="w-4 h-4" />
          Back to Organizations
        </Link>
      </div>

      <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100 mb-6">
        <div className="flex items-start justify-between">
          <div className="flex items-start gap-4">
            <div className="w-14 h-14 bg-blue-100 rounded-xl flex items-center justify-center">
              <Building2 className="w-7 h-7 text-blue-600" />
            </div>
            <div>
              <h1 className="text-2xl font-bold text-gray-900">{workspace.name}</h1>
              <p className="text-gray-500">{workspace.workspace_id}</p>
              {workspace.description && (
                <p className="text-gray-400 mt-1">{workspace.description}</p>
              )}
            </div>
          </div>
          <button className="p-2 text-gray-400 hover:text-gray-600">
            <Settings className="w-5 h-5" />
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
        <div className="bg-white rounded-xl p-4 shadow-sm border border-gray-100">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-purple-100 rounded-lg flex items-center justify-center">
              <Users className="w-5 h-5 text-purple-600" />
            </div>
            <div>
              <p className="text-2xl font-bold text-gray-900">{peers.length}</p>
              <p className="text-sm text-gray-500">Participants</p>
            </div>
          </div>
        </div>
        <div className="bg-white rounded-xl p-4 shadow-sm border border-gray-100">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-green-100 rounded-lg flex items-center justify-center">
              <MessageSquare className="w-5 h-5 text-green-600" />
            </div>
            <div>
              <p className="text-2xl font-bold text-gray-900">{sessions.length}</p>
              <p className="text-sm text-gray-500">Conversations</p>
            </div>
          </div>
        </div>
        <div className="bg-white rounded-xl p-4 shadow-sm border border-gray-100">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-orange-100 rounded-lg flex items-center justify-center">
              <Building2 className="w-5 h-5 text-orange-600" />
            </div>
            <div>
              <p className="text-2xl font-bold text-gray-900">
                {new Date(workspace.created_at).toLocaleDateString()}
              </p>
              <p className="text-sm text-gray-500">Created</p>
            </div>
          </div>
        </div>
      </div>

      <div className="border-b border-gray-200 mb-6">
        <nav className="flex gap-6">
          {[
            { id: 'overview', label: 'Overview' },
            { id: 'sessions', label: 'Conversations' },
            { id: 'participants', label: 'Participants' },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setActiveTab(tab.id as typeof activeTab)}
              className={`pb-3 text-sm font-medium transition-colors ${
                activeTab === tab.id
                  ? 'text-blue-600 border-b-2 border-blue-600'
                  : 'text-gray-500 hover:text-gray-700'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>
      </div>

      {activeTab === 'overview' && (
        <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
          <h3 className="font-semibold text-gray-900 mb-4">Configuration</h3>
          <pre className="bg-gray-50 p-4 rounded-lg text-sm overflow-x-auto">
            {JSON.stringify(workspace.config, null, 2) || '{}'}
          </pre>
        </div>
      )}

      {activeTab === 'sessions' && (
        <div className="space-y-3">
          {sessions.length === 0 ? (
            <div className="bg-white rounded-xl p-8 text-center">
              <MessageSquare className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <p className="text-gray-500">No conversations yet</p>
              <Link to="/sessions" className="text-blue-600 hover:underline mt-2 inline-block">
                Create one
              </Link>
            </div>
          ) : (
            sessions.map((session) => (
              <Link
                key={session.session_id}
                to={`/sessions/${session.session_id}`}
                className="block bg-white rounded-xl p-4 shadow-sm border border-gray-100 hover:border-gray-200"
              >
                <p className="font-medium text-gray-900">{session.session_id}</p>
                {session.description && (
                  <p className="text-sm text-gray-500">{session.description}</p>
                )}
              </Link>
            ))
          )}
        </div>
      )}

      {activeTab === 'participants' && (
        <div className="space-y-3">
          {peers.length === 0 ? (
            <div className="bg-white rounded-xl p-8 text-center">
              <Users className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <p className="text-gray-500">No participants yet</p>
              <Link to="/peers" className="text-blue-600 hover:underline mt-2 inline-block">
                Add one
              </Link>
            </div>
          ) : (
            peers.map((peer) => (
              <div
                key={peer.peer_id}
                className="bg-white rounded-xl p-4 shadow-sm border border-gray-100"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <p className="font-medium text-gray-900">{peer.name}</p>
                    <p className="text-sm text-gray-500">{peer.peer_id}</p>
                  </div>
                  <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                    peer.type === 'user' ? 'bg-purple-100 text-purple-700' :
                    peer.type === 'agent' ? 'bg-green-100 text-green-700' :
                    'bg-gray-100 text-gray-700'
                  }`}>
                    {peer.type}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
