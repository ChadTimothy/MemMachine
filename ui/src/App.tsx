import { useState, createContext, useContext } from 'react';
import { BrowserRouter, Routes, Route, Link, useLocation } from 'react-router-dom';
import {
  Building2,
  Users,
  MessageSquare,
  Brain,
  Key,
  Search,
  LogOut,
} from 'lucide-react';
import api from './api/client';
import type { Workspace } from './types';
import Dashboard from './pages/Dashboard';
import Workspaces from './pages/Workspaces';
import WorkspaceDetail from './pages/WorkspaceDetail';
import Peers from './pages/Peers';
import Sessions from './pages/Sessions';
import SessionDetail from './pages/SessionDetail';
import SearchPage from './pages/Search';
import ApiKeys from './pages/ApiKeys';
import Login from './pages/Login';
import './index.css';

interface AppContextType {
  apiKey: string | null;
  setApiKey: (key: string | null) => void;
  workspaces: Workspace[];
  setWorkspaces: (ws: Workspace[]) => void;
  currentWorkspace: Workspace | null;
  setCurrentWorkspace: (ws: Workspace | null) => void;
}

const AppContext = createContext<AppContextType | null>(null);

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used within AppProvider');
  return ctx;
}

function Sidebar() {
  const location = useLocation();
  const { currentWorkspace, setApiKey } = useApp();

  const adminItems = [
    { icon: Building2, label: 'Organizations', path: '/workspaces' },
    { icon: Users, label: 'Participants', path: '/peers' },
    { icon: Key, label: 'Access Tokens', path: '/api-keys' },
  ];

  const participantItems = [
    { icon: MessageSquare, label: 'Conversations', path: '/sessions' },
    { icon: Search, label: 'Memory Search', path: '/search' },
  ];

  const isActive = (path: string) => location.pathname.startsWith(path);

  return (
    <div className="w-64 bg-gray-900 text-white flex flex-col h-screen">
      <div className="p-4 border-b border-gray-800">
        <div className="flex items-center gap-2">
          <Brain className="w-8 h-8 text-blue-400" />
          <span className="text-xl font-bold">MemMachine</span>
        </div>
      </div>

      <nav className="flex-1 p-4 overflow-y-auto">
        {currentWorkspace && (
          <div className="mb-6">
            <div className="text-xs font-semibold text-gray-500 uppercase mb-2">
              Current Organization
            </div>
            <div className="px-3 py-2 bg-gray-800 rounded-lg">
              {currentWorkspace.name}
            </div>
          </div>
        )}

        <div className="mb-6">
          <div className="text-xs font-semibold text-gray-500 uppercase mb-2">
            Admin
          </div>
          <ul className="space-y-1">
            {adminItems.map((item) => (
              <li key={item.path}>
                <Link
                  to={item.path}
                  className={`flex items-center gap-3 px-3 py-2 rounded-lg transition-colors ${
                    isActive(item.path)
                      ? 'bg-blue-600 text-white'
                      : 'text-gray-400 hover:bg-gray-800 hover:text-white'
                  }`}
                >
                  <item.icon className="w-5 h-5" />
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </div>

        <div>
          <div className="text-xs font-semibold text-gray-500 uppercase mb-2">
            Participant
          </div>
          <ul className="space-y-1">
            {participantItems.map((item) => (
              <li key={item.path}>
                <Link
                  to={item.path}
                  className={`flex items-center gap-3 px-3 py-2 rounded-lg transition-colors ${
                    isActive(item.path)
                      ? 'bg-blue-600 text-white'
                      : 'text-gray-400 hover:bg-gray-800 hover:text-white'
                  }`}
                >
                  <item.icon className="w-5 h-5" />
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </nav>

      <div className="p-4 border-t border-gray-800">
        <button
          onClick={() => {
            setApiKey(null);
            localStorage.removeItem('apiKey');
          }}
          className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors w-full"
        >
          <LogOut className="w-5 h-5" />
          Sign Out
        </button>
      </div>
    </div>
  );
}

function AppContent() {
  const [apiKey, setApiKeyState] = useState<string | null>(
    localStorage.getItem('apiKey')
  );
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [currentWorkspace, setCurrentWorkspace] = useState<Workspace | null>(null);

  const setApiKey = (key: string | null) => {
    setApiKeyState(key);
    if (key) {
      localStorage.setItem('apiKey', key);
      api.setApiKey(key);
    } else {
      localStorage.removeItem('apiKey');
    }
  };

  if (!apiKey) {
    return <Login onLogin={setApiKey} />;
  }

  api.setApiKey(apiKey);

  return (
    <AppContext.Provider
      value={{
        apiKey,
        setApiKey,
        workspaces,
        setWorkspaces,
        currentWorkspace,
        setCurrentWorkspace,
      }}
    >
      <div className="flex h-screen bg-gray-50">
        <Sidebar />
        <main className="flex-1 overflow-y-auto">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/workspaces" element={<Workspaces />} />
            <Route path="/workspaces/:id" element={<WorkspaceDetail />} />
            <Route path="/peers" element={<Peers />} />
            <Route path="/sessions" element={<Sessions />} />
            <Route path="/sessions/:id" element={<SessionDetail />} />
            <Route path="/search" element={<SearchPage />} />
            <Route path="/api-keys" element={<ApiKeys />} />
          </Routes>
        </main>
      </div>
    </AppContext.Provider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppContent />
    </BrowserRouter>
  );
}
