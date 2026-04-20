import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../api';
import { Filter, ChevronDown } from 'lucide-react';

const fmt = (v) => 'US$ ' + (v || 0).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2});
const fmtDate = (d) => {
  if (!d) return '-';
  if (/^\d{4}-\d{2}-\d{2}/.test(d)) {
    const parts = d.substring(0,10).split('-');
    return `${parts[2]}/${parts[1]}/${parts[0]}`;
  }
  return d;
};

function classifyType(v, all) {
  const src = v.utm_source || v.utm_campaign || '';
  if (src) return { tipo: 'Rastreada', color: 'var(--green)', bg: 'rgba(16,185,129,0.15)' };
  if (v.comprador_email) {
    const dv = new Date(v.data_venda).getTime();
    const isUpsell = all.some(o => {
      if (o.transaction_id === v.transaction_id) return false;
      if (o.comprador_email !== v.comprador_email) return false;
      if (o.produto === v.produto) return false;
      return Math.abs(new Date(o.data_venda).getTime() - dv) < 60 * 60 * 1000;
    });
    if (isUpsell) return { tipo: 'Upsell', color: 'var(--orange)', bg: 'rgba(245,158,11,0.15)' };
  }
  return { tipo: 'Orgânica', color: 'var(--text-3)', bg: 'rgba(255,255,255,0.06)' };
}

export default function Transactions() {
  const [data, setData] = useState(null);
  const [allVendas, setAllVendas] = useState([]);
  const [filtered, setFiltered] = useState([]);

  // Filters
  const [produto, setProduto] = useState('');
  const [status, setStatus] = useState('APPROVED');
  const [tipo, setTipo] = useState('');
  const [campanha, setCampanha] = useState('');
  const [ordem, setOrdem] = useState('data_desc');
  const [dateStart, setDateStart] = useState('');
  const [dateEnd, setDateEnd] = useState('');
  const [busca, setBusca] = useState('');

  // Optional columns (persisted)
  const [showCols, setShowCols] = useState(false);
  const [colNome, setColNome] = useState(() => localStorage.getItem('lt_col_nome') === '1');
  const [colEmail, setColEmail] = useState(() => localStorage.getItem('lt_col_email') === '1');

  const toggleColNome = (v) => { setColNome(v); localStorage.setItem('lt_col_nome', v ? '1' : '0'); };
  const toggleColEmail = (v) => { setColEmail(v); localStorage.setItem('lt_col_email', v ? '1' : '0'); };

  useEffect(() => {
    api.getVendas().then(d => {
      setData(d);
      setAllVendas(d?.recentes || []);
    });
  }, []);

  // Filter & sort
  useEffect(() => {
    let v = [...allVendas];
    if (produto) v = v.filter(x => x.produto === produto);
    if (status) v = v.filter(x => x.status === status);
    if (campanha) v = v.filter(x => (x.utm_source || x.utm_campaign) === campanha);
    if (tipo) v = v.filter(x => classifyType(x, allVendas).tipo === tipo);
    if (dateStart) v = v.filter(x => x.data_venda >= dateStart);
    if (dateEnd) v = v.filter(x => x.data_venda <= dateEnd + 'T23:59:59');
    if (busca) {
      const q = busca.toLowerCase();
      v = v.filter(x =>
        (x.produto || '').toLowerCase().includes(q) ||
        (x.comprador_nome || '').toLowerCase().includes(q) ||
        (x.comprador_email || '').toLowerCase().includes(q) ||
        (x.utm_source || '').toLowerCase().includes(q) ||
        (x.utm_campaign || '').toLowerCase().includes(q) ||
        (x.transaction_id || '').toLowerCase().includes(q) ||
        (x.pais || '').toLowerCase().includes(q)
      );
    }

    if (ordem === 'data_desc') v.sort((a, b) => (b.data_venda || '').localeCompare(a.data_venda || ''));
    else if (ordem === 'data_asc') v.sort((a, b) => (a.data_venda || '').localeCompare(b.data_venda || ''));
    else if (ordem === 'valor_desc') v.sort((a, b) => (b.valor || 0) - (a.valor || 0));
    else if (ordem === 'valor_asc') v.sort((a, b) => (a.valor || 0) - (b.valor || 0));

    setFiltered(v);
  }, [allVendas, produto, status, tipo, campanha, ordem, dateStart, dateEnd, busca]);

  if (!data) return (
    <div style={{flex:1, display:'flex', alignItems:'center', justifyContent:'center'}}>
      <div style={{width:24, height:24, border:'2px solid var(--green)', borderTopColor:'transparent', borderRadius:'50%', animation:'spin 1s linear infinite'}} />
    </div>
  );

  const produtos = [...new Set(allVendas.map(v => v.produto).filter(Boolean))];
  const statuses = [...new Set(allVendas.map(v => v.status).filter(Boolean))];
  const campanhas = [...new Set(allVendas.map(v => v.utm_source || v.utm_campaign).filter(Boolean))];

  // Stats baseados nos filtros atuais
  const filteredApproved = filtered.filter(v => ['APPROVED','COMPLETE'].includes(v.status));
  const filteredReceita = filteredApproved.reduce((s, v) => s + (v.valor || 0), 0);
  const filteredCount = filteredApproved.length;
  const filteredTicket = filteredCount > 0 ? filteredReceita / filteredCount : 0;
  const today = new Date().toISOString().slice(0, 10);
  const filteredHoje = filteredApproved.filter(v => (v.data_venda || '').startsWith(today));
  const filteredReceitaHoje = filteredHoje.reduce((s, v) => s + (v.valor || 0), 0);

  const statusColor = (s) => {
    if (['APPROVED', 'COMPLETE'].includes(s)) return 'var(--green)';
    if (['CANCELED', 'REFUNDED', 'CHARGEBACK'].includes(s)) return 'var(--red)';
    return 'var(--orange)';
  };

  return (
    <div className="fade-in" style={{flex:1}}>
      <div className="page-header">
        <div>
          <h1>Vendas</h1>
          <p style={{fontSize:12, color:'var(--text-3)', marginTop:2}}>Transacoes individuais via Webhook + CSV</p>
        </div>
        <div className="header-actions">
          <button className={`btn btn-filter ${showCols ? 'active' : ''}`} onClick={() => setShowCols(!showCols)}>
            <Filter size={14} /> Colunas
          </button>
        </div>
      </div>

      {/* Optional columns panel */}
      {showCols && (
        <div style={{padding:'12px 32px', borderBottom:'1px solid var(--border)', background:'rgba(18,24,38,0.4)', display:'flex', gap:16, alignItems:'center'}}>
          <span style={{fontSize:11, color:'var(--text-3)'}}>Colunas opcionais:</span>
          <label style={{fontSize:12, color:'var(--text-2)', cursor:'pointer', display:'flex', alignItems:'center', gap:4}}>
            <input type="checkbox" checked={colNome} onChange={e => toggleColNome(e.target.checked)} /> Nome do cliente
          </label>
          <label style={{fontSize:12, color:'var(--text-2)', cursor:'pointer', display:'flex', alignItems:'center', gap:4}}>
            <input type="checkbox" checked={colEmail} onChange={e => toggleColEmail(e.target.checked)} /> Email
          </label>
        </div>
      )}

      <div style={{padding:32}}>
        {/* Stats */}
        <div style={{display:'grid', gridTemplateColumns:'repeat(5, 1fr)', gap:16, marginBottom:24}}>
          {[
            {l:'Vendas', v:filteredCount, c:'var(--green)'},
            {l:'Receita', v:fmt(filteredReceita), c:'var(--green)'},
            {l:'Vendas Hoje', v:filteredHoje.length, c:'var(--text-1)'},
            {l:'Receita Hoje', v:fmt(filteredReceitaHoje), c:'var(--text-1)'},
            {l:'Ticket Médio', v:fmt(filteredTicket), c:'var(--blue)'},
          ].map((s, i) => (
            <div key={i} className="glass" style={{padding:'14px 18px'}}>
              <div style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px'}}>{s.l}</div>
              <div style={{fontSize:20, fontWeight:700, color:s.c, marginTop:4, fontVariantNumeric:'tabular-nums'}}>{s.v}</div>
            </div>
          ))}
        </div>

        {/* Filters */}
        <div style={{display:'flex', gap:8, marginBottom:16, flexWrap:'wrap', alignItems:'center'}}>
          <input value={busca} onChange={e => setBusca(e.target.value)} placeholder="Buscar produto, nome, email, campanha..."
            style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-1)', fontSize:11, fontFamily:'Inter', minWidth:240}} />
          <select value={produto} onChange={e => setProduto(e.target.value)} style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontSize:11, fontFamily:'Inter'}}>
            <option value="">Todos os produtos</option>
            {produtos.map(p => <option key={p} value={p}>{p.substring(0,50)}</option>)}
          </select>
          <select value={status} onChange={e => setStatus(e.target.value)} style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontSize:11, fontFamily:'Inter'}}>
            <option value="">Todos os status</option>
            {statuses.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <select value={tipo} onChange={e => setTipo(e.target.value)} style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontSize:11, fontFamily:'Inter'}}>
            <option value="">Todos os tipos</option>
            <option value="Rastreada">Rastreada</option>
            <option value="Upsell">Upsell</option>
            <option value="Orgânica">Orgânica</option>
          </select>
          <select value={campanha} onChange={e => setCampanha(e.target.value)} style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontSize:11, fontFamily:'Inter'}}>
            <option value="">Todas as campanhas</option>
            {campanhas.map(c => <option key={c} value={c}>{c}</option>)}
          </select>
          <input type="date" value={dateStart} onChange={e => setDateStart(e.target.value)} style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontSize:11, fontFamily:'Inter'}} />
          <input type="date" value={dateEnd} onChange={e => setDateEnd(e.target.value)} style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontSize:11, fontFamily:'Inter'}} />
          <select value={ordem} onChange={e => setOrdem(e.target.value)} style={{padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontSize:11, fontFamily:'Inter'}}>
            <option value="data_desc">Mais recentes</option>
            <option value="data_asc">Mais antigos</option>
            <option value="valor_desc">Maior valor</option>
            <option value="valor_asc">Menor valor</option>
          </select>
          <span style={{fontSize:11, color:'var(--text-3)', marginLeft:4}}>{filtered.length} vendas</span>
        </div>

        {/* Table */}
        <div className="glass" style={{padding:0, overflow:'hidden'}}>
          <div style={{overflowX:'auto'}}>
            <table style={{width:'100%', borderCollapse:'collapse'}}>
              <thead>
                <tr>
                  {['Data','Produto','Valor','Status','Tipo','País','Video/Campanha', ...(colNome ? ['Cliente'] : []), ...(colEmail ? ['Email'] : [])].map((h,i) => (
                    <th key={i} style={{padding:'12px 12px', textAlign:'left', color:'var(--text-3)', fontSize:10, textTransform:'uppercase', letterSpacing:'0.5px', borderBottom:'1px solid var(--border)', fontWeight:600, whiteSpace:'nowrap', background:'rgba(18,24,38,0.4)'}}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {filtered.length === 0 && (
                  <tr><td colSpan={20} style={{textAlign:'center', color:'var(--text-3)', padding:40, fontSize:13}}>Nenhuma venda encontrada</td></tr>
                )}
                {filtered.slice(0, 200).map((v, i) => {
                  const t = classifyType(v, allVendas);
                  return (
                    <tr key={i} style={{transition:'background 0.15s'}}
                      onMouseEnter={e => e.currentTarget.style.background='rgba(255,255,255,0.02)'}
                      onMouseLeave={e => e.currentTarget.style.background='transparent'}>
                      <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:12, color:'var(--text-2)'}}>{fmtDate(v.data_venda)}</td>
                      <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:12, maxWidth:220, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>{v.produto || '-'}</td>
                      <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:12, fontWeight:600}}>{fmt(v.valor)}</td>
                      <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:11, fontWeight:600, color:statusColor(v.status)}}>{v.status || '-'}</td>
                      <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)'}}>
                        <span style={{padding:'2px 8px', borderRadius:10, fontSize:10, fontWeight:600, color:t.color, background:t.bg}}>{t.tipo}</span>
                      </td>
                      <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:12, color:'var(--text-2)'}}>{v.pais || '-'}</td>
                      <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:11, color:'var(--text-3)'}}>{v.utm_source || v.utm_campaign || '-'}</td>
                      {colNome && <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:11, color:'var(--text-3)'}}>{v.comprador_nome || '-'}</td>}
                      {colEmail && <td style={{padding:'10px 12px', borderBottom:'1px solid var(--border)', fontSize:11, color:'var(--text-3)'}}>{v.comprador_email || '-'}</td>}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
