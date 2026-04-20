import { DollarSign, AlertTriangle, Percent, ShoppingCart } from 'lucide-react';

const TYPES = {
  revenue: { gradient: 'linear-gradient(135deg,#10b981,#059669)', icon: DollarSign, iconBg: 'rgba(16,185,129,0.15)', iconColor: '#10b981' },
  danger: { gradient: 'linear-gradient(135deg,#ef4444,#b91c1c)', icon: AlertTriangle, iconBg: 'rgba(239,68,68,0.15)', iconColor: '#ef4444' },
  warning: { gradient: 'linear-gradient(135deg,#f59e0b,#d97706)', icon: Percent, iconBg: 'rgba(245,158,11,0.15)', iconColor: '#f59e0b' },
  info: { gradient: 'linear-gradient(135deg,#3b82f6,#2563eb)', icon: ShoppingCart, iconBg: 'rgba(59,130,246,0.15)', iconColor: '#3b82f6' },
};

export default function StatCard({ label, value, type = 'info' }) {
  const t = TYPES[type] || TYPES.info;
  const Icon = t.icon;

  return (
    <div className="glass stat-card">
      <div className="stat-card-bar" style={{background: t.gradient}} />
      <div className="stat-card-body">
        <div className="stat-card-info">
          <div className="label">{label}</div>
          <div className="value">{value}</div>
        </div>
        <div className="stat-card-icon" style={{background: t.iconBg}}>
          <Icon size={20} style={{color: t.iconColor}} />
        </div>
      </div>
    </div>
  );
}
