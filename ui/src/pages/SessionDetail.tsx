import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { ArrowLeft, Send, Info } from 'lucide-react';
import { useApp } from '../App';
import api from '../api/client';
import type { Session } from '../types';

export default function SessionDetail() {
  const { id } = useParams<{ id: string }>();
  const { currentWorkspace } = useApp();
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [showAddMessage, setShowAddMessage] = useState(false);
  const [newMessage, setNewMessage] = useState('');
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (currentWorkspace && id) {
      loadData();
    }
  }, [currentWorkspace, id]);

  async function loadData() {
    if (!currentWorkspace || !id) return;
    try {
      const s = await api.getSession(currentWorkspace.workspace_id, id);
      setSession(s);
    } catch (e) {
      console.error('Failed to load session:', e);
    } finally {
      setLoading(false);
    }
  }

  async function handleSendMessage() {
    if (!currentWorkspace || !id || !newMessage.trim()) return;
    setSending(true);
    try {
      await api.addMemory(currentWorkspace.workspace_id, {
        content: newMessage,
        session_id: id,
        role: 'user',
      });
      setNewMessage('');
      setShowAddMessage(false);
      loadData();
    } catch (e) {
      console.error('Failed to add message:', e);
    } finally {
      setSending(false);
    }
  }

  if (!currentWorkspace) {
    return (
      <div className="p-8">
        <p className="text-gray-500">Please select an organization first</p>
      </div>
    );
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

  if (!session) {
    return (
      <div className="p-8">
        <p className="text-gray-500">Session not found</p>
      </div>
    );
  }

  return (
    <div className="p-8">
      <div className="mb-6">
        <Link to="/sessions" className="inline-flex items-center gap-2 text-gray-500 hover:text-gray-700">
          <ArrowLeft className="w-4 h-4" />
          Back to Conversations
        </Link>
      </div>

      <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100 mb-6">
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-2xl font-bold text-gray-900">{session.session_id}</h1>
            {session.description && (
              <p className="text-gray-500 mt-1">{session.description}</p>
            )}
            <p className="text-sm text-gray-400 mt-2">
              Created: {new Date(session.created_at).toLocaleString()}
            </p>
          </div>
          <button
            onClick={() => setShowAddMessage(true)}
            className="inline-flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
          >
            <Send className="w-4 h-4" />
            Add Message
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2">
          <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
            <h2 className="font-semibold text-gray-900 mb-4">Session Details</h2>
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <p className="text-sm font-medium text-gray-500">Session ID</p>
                  <p className="text-gray-900 font-mono text-sm">{session.session_id}</p>
                </div>
                <div>
                  <p className="text-sm font-medium text-gray-500">Workspace</p>
                  <p className="text-gray-900 font-mono text-sm">{session.workspace_id}</p>
                </div>
                <div>
                  <p className="text-sm font-medium text-gray-500">Created</p>
                  <p className="text-gray-900 text-sm">{new Date(session.created_at).toLocaleString()}</p>
                </div>
                <div>
                  <p className="text-sm font-medium text-gray-500">Updated</p>
                  <p className="text-gray-900 text-sm">
                    {session.updated_at ? new Date(session.updated_at).toLocaleString() : 'N/A'}
                  </p>
                </div>
              </div>
              {session.description && (
                <div>
                  <p className="text-sm font-medium text-gray-500">Description</p>
                  <p className="text-gray-900 text-sm mt-1">{session.description}</p>
                </div>
              )}
            </div>
          </div>
        </div>

        <div>
          <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
            <h2 className="font-semibold text-gray-900 mb-4">
              <Info className="w-5 h-5 inline mr-2" />
              Session Info
            </h2>
            {(!session.user_metadata || Object.keys(session.user_metadata).length === 0) ? (
              <p className="text-gray-500 text-sm">No metadata</p>
            ) : (
              <div className="space-y-3">
                {Object.entries(session.user_metadata).map(([key, value]) => (
                  <div key={key}>
                    <p className="text-xs font-medium text-gray-500 uppercase">{key}</p>
                    <p className="text-sm text-gray-900">
                      {typeof value === 'object' ? JSON.stringify(value) : String(value)}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {showAddMessage && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl p-6 w-full max-w-md">
            <h2 className="text-xl font-semibold mb-4">Add Message</h2>
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Message Content
                </label>
                <textarea
                  value={newMessage}
                  onChange={(e) => setNewMessage(e.target.value)}
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                  rows={4}
                  placeholder="Enter message..."
                />
              </div>
            </div>
            <div className="flex justify-end gap-3 mt-6">
              <button
                onClick={() => setShowAddMessage(false)}
                className="px-4 py-2 text-gray-600 hover:bg-gray-100 rounded-lg"
              >
                Cancel
              </button>
              <button
                onClick={handleSendMessage}
                disabled={sending || !newMessage.trim()}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
              >
                {sending ? 'Sending...' : 'Send'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
