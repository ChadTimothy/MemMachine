import { useState, useEffect } from 'react';
import { Search as SearchIcon, Brain } from 'lucide-react';
import { useApp } from '../App';
import api from '../api/client';
import type { SearchResult } from '../types';

export default function SearchPage() {
  const { currentWorkspace } = useApp();
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<SearchResult | null>(null);
  const [error, setError] = useState('');
  const [sessionId, setSessionId] = useState('');

  useEffect(() => {
    // Reset session filter when workspace changes
    setSessionId('');
    setResults(null);
  }, [currentWorkspace]);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!currentWorkspace) {
      setError('Please select an organization first');
      return;
    }
    if (!query.trim()) {
      setError('Please enter a search query');
      return;
    }
    setSearching(true);
    setError('');
    try {
      const searchData: { query: string; top_k: number; session_ids?: string[] } = {
        query,
        top_k: 20,
      };
      if (sessionId.trim()) {
        searchData.session_ids = [sessionId.trim()];
      }
      const r = await api.searchMemories(currentWorkspace.workspace_id, searchData);
      setResults(r);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Search failed');
    } finally {
      setSearching(false);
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
      <div className="mb-8">
        <h1 className="text-2xl font-bold text-gray-900">Memory Search</h1>
        <p className="text-gray-500">Search across episodic and semantic memories</p>
      </div>

      <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100 mb-6">
        <form onSubmit={handleSearch} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Organization
              </label>
              <input
                type="text"
                value={currentWorkspace.workspace_id}
                disabled
                className="w-full px-3 py-2 border border-gray-200 rounded-lg bg-gray-50 text-gray-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Session ID (optional)
              </label>
              <input
                type="text"
                value={sessionId}
                onChange={(e) => setSessionId(e.target.value)}
                className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="Filter by session..."
              />
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Search Query
            </label>
            <div className="relative">
              <SearchIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-gray-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="w-full pl-10 pr-4 py-3 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                placeholder="What did the user say about their preferences?"
              />
            </div>
          </div>
          {error && <p className="text-sm text-red-500">{error}</p>}
          <button
            type="submit"
            disabled={searching}
            className="w-full py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50"
          >
            {searching ? 'Searching...' : 'Search Memories'}
          </button>
        </form>
      </div>

      {results && (
        <div className="space-y-6">
          {results.episodic && results.episodic.episodes.length > 0 && (
            <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
              <h2 className="font-semibold text-gray-900 mb-4">
                <Brain className="w-5 h-5 inline mr-2" />
                Episodic Memories ({results.episodic.episodes.length})
              </h2>
              <div className="space-y-3">
                {results.episodic.episodes.map((ep, i) => (
                  <div key={ep.uid || i} className="border-b border-gray-100 pb-3 last:border-0">
                    <div className="flex items-center justify-between mb-2">
                      <span className="text-sm font-medium text-gray-900">{ep.producer_id}</span>
                      {ep.score && (
                        <span className="text-xs text-gray-400">Score: {ep.score.toFixed(2)}</span>
                      )}
                    </div>
                    <p className="text-gray-700">{ep.content}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {results.semantic && results.semantic.features.length > 0 && (
            <div className="bg-white rounded-xl p-6 shadow-sm border border-gray-100">
              <h2 className="font-semibold text-gray-900 mb-4">
                <Brain className="w-5 h-5 inline mr-2" />
                Semantic Memories ({results.semantic.features.length})
              </h2>
              <div className="space-y-3">
                {results.semantic.features.map((f, i) => (
                  <div key={f.feature_id || i} className="border-b border-gray-100 pb-3 last:border-0">
                    <div className="flex items-center gap-2 mb-2">
                      <span className="text-sm font-medium text-gray-900">{f.feature_name}</span>
                      <span className="px-2 py-0.5 bg-blue-100 text-blue-700 text-xs rounded-full">
                        {f.category}
                      </span>
                    </div>
                    <p className="text-gray-700">{f.value}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {(!results.episodic?.episodes.length && !results.semantic?.features.length) && (
            <div className="text-center py-8">
              <SearchIcon className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <p className="text-gray-500">No results found</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
