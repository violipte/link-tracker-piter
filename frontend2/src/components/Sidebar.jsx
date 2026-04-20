import { Link2, DollarSign, Play, LogOut, RefreshCw, TrendingUp, ShoppingCart, Code } from 'lucide-react';
import { api } from '../api';
import { useState } from 'react';

const NAV = [
  { id: 'vendas', label: 'Visao Geral', icon: TrendingUp },
  { id: 'transactions', label: 'Vendas', icon: ShoppingCart },
  { id: 'links', label: 'Links', icon: Link2 },
  { id: 'youtube', label: 'YouTube', icon: Play },
];

export default function Sidebar({ activePage, onNavigate, onShowTracker }) {
  const [syncing, setSyncing] = useState(false);

  const handleSync = async () => {
    setSyncing(true);
    try {
      const d = await api.syncHotmart();
      alert(d?.ok ? `${d.sincronizadas} vendas sincronizadas` : (d?.erro || 'Erro'));
    } catch { alert('Erro'); }
    setSyncing(false);
  };

  return (
    <nav className="sidebar">
      <div className="sidebar-logo">
        <div className="sidebar-logo-icon"><TrendingUp size={20} color="white" /></div>
        <div className="sidebar-logo-text">
          <h2>Link Tracker 2.0</h2>
          <span>Analytics Dashboard</span>
        </div>
      </div>

      <div className="sidebar-nav">
        <ul>
          {NAV.map(item => (
            <li key={item.id}>
              <a onClick={() => onNavigate(item.id)} className={activePage === item.id ? 'active' : ''}>
                <item.icon size={18} />
                <span>{item.label}</span>
              </a>
            </li>
          ))}
        </ul>
      </div>

      <div className="sidebar-status">
        <div className="dot" />
        <span>Webhook Ativo</span>
      </div>

      <div className="sidebar-footer">
        <button className="btn-sync" onClick={onShowTracker}>
          <Code size={14} /> Código Tracker
        </button>
        <button className="btn-sync" onClick={handleSync} disabled={syncing}>
          <RefreshCw size={14} className={syncing ? 'spinning' : ''} />
          {syncing ? 'Sincronizando...' : 'Sync Hotmart'}
        </button>
        <button className="btn-logout" onClick={() => { api.logout(); window.location.href='/login'; }}>
          <LogOut size={14} /> Sair
        </button>
      </div>
    </nav>
  );
}
