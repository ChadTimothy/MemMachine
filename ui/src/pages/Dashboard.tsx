import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Building2, Users, MessageSquare, Brain, ChevronRight, Plus } from 'lucide-react';
import { useApp } from '../App';
import api from '../api/client';
import type { Session } from '../types';

export default function Dashboard() {
  const { currentWorkspace, setCurrentWorkspace, workspaces, setWorkspaces } = useApp();
  const [sessions, setSessions] = useState<Session[]>([]);
  const [peerCount, setPeerCount] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function loadData() {
      try {
        const ws = await api.getWorkspaces();
        setWorkspaces(ws);
        if (ws.length > 0 && !currentWorkspace) {
          setCurrentWorkspace(ws[0]);
        }
      } catch (e) {
        console.error('Failed to load workspaces:', e);
      }
    }
    loadData();
  }, []);

  useEffect(() => {
    async function loadSessions() {
      if (!currentWorkspace) return;
      try {
        const [s, peers] = await Promise.all([
          api.getSessions(currentWorkspace.workspace_id),
          api.getPeers(currentWorkspace.workspace_id).catch(() => []),
        ]);
        setSessions(s);
        setPeerCount(peers.length);
      } catch (e) {
        console.error('Failed to load sessions:', e);
      } finally {
        setLoading(false);
      }
    }
    loadSessions();
  }, [currentWorkspace]);

  const stats = [
    { icon: Building2, label: 'Organizations', value: workspaces.length, bgClass: 'bg-blue-100', textClass: 'text-blue-600' },
    { icon: Users, label: 'Participants', value: peerCount, bgClass: 'bg-purple-100', textClass: 'text-purple-600' },
    { icon: MessageSquare, label: 'Conversations', value: sessions.length, bgClass: 'bg-green-100', textClass: 'text-green-600' },
    { icon: Brain, label: 'Memories', value: '-', bgClass: 'bg-orange-100', textClass: 'text-orange-600' },
  ];

  return (
    <div className="p-8">
      <div className="mb-8">
        <h1 className="text-2xl font-bold text-gray-900">Dashboard</h1>
        <p className="text-gray-500">Overview of your memory system</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
        {stats.map((stat) => (
          <div key={stat.label} className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
            <div className={`w-12 h-12 rounded-lg ${stat.bgClass} flex items-center justify-center mb-4`}>
              <stat.icon className={`w-6 h-6 ${stat.textClass}`} />
            </div>
            <p className="text-3xl font-bold text-gray-900">{stat.value}</p>
            <p className="text-sm text-gray-500">{stat.label}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-semibold text-gray-900">Recent Conversations</h2>
            <Link to="/sessions" className="text-sm text-blue-600 hover:underline">
              View All
            </Link>
          </div>
          {loading ? (
            <div className="animate-pulse space-y-3">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-12 bg-gray-100 rounded-lg" />
              ))}
            </div>
          ) : sessions.length === 0 ? (
            <p className="text-gray-500 text-center py-8">No conversations yet</p>
          ) : (
            <div className="space-y-3">
              {sessions.slice(0, 5).map((session) => (
                <Link
                  key={session.session_id}
                  to={`/sessions/${session.session_id}`}
                  className="flex items-center justify-between p-3 rounded-lg hover:bg-gray-50 transition-colors"
                >
                  <div>
                    <p className="font-medium text-gray-900">{session.session_id}</p>
                    {session.description && (
                      <p className="text-sm text-gray-500">{session.description}</p>
                    )}
                  </div>
                  <ChevronRight className="w-5 h-5 text-gray-400" />
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-semibold text-gray-900">Organizations</h2>
            <Link to="/workspaces" className="text-sm text-blue-600 hover:underline">
              Manage
            </Link>
          </div>
          {loading ? (
            <div className="animate-pulse space-y-3">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-12 bg-gray-100 rounded-lg" />
              ))}
            </div>
          ) : workspaces.length === 0 ? (
            <div className="text-center py-8">
              <p className="text-gray-500 mb-4">No organizations yet</p>
              <Link
                to="/workspaces"
                className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
              >
                <Plus className="w-4 h-4" />
                Create Organization
              </Link>
            </div>
          ) : (
            <div className="space-y-3">
              {workspaces.slice(0, 5).map((ws) => (
                <Link
                  key={ws.workspace_id}
                  to={`/workspaces/${ws.workspace_id}`}
                  className="flex items-center justify-between p-3 rounded-lg hover:bg-gray-50 transition-colors"
                >
                  <div>
                    <p className="font-medium text-gray-900">{ws.name}</p>
                    <p className="text-sm text-gray-500">{ws.workspace_id}</p>
                  </div>
                  <ChevronRight className="w-5 h-5 text-gray-400" />
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
