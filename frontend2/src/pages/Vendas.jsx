import { useState, useEffect, useCallback } from 'react';
import { api } from '../api';
import StatCard from '../components/StatCard';
import { Upload, Filter, X, Plus, Trash2, Edit2, ChevronDown, Tag, Layers } from 'lucide-react';
import { AreaChart, Area, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, BarChart, Bar, Legend, ComposedChart, Line, PieChart, Pie, Cell } from 'recharts';

const fmt = (v) => 'US$ ' + (v || 0).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2});

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="glass" style={{padding:'12px 16px', fontSize:12, borderRadius:10}}>
      <div style={{color:'var(--text-3)', marginBottom:6}}>{label}</div>
      {payload.map((p, i) => (
        <div key={i} style={{display:'flex', alignItems:'center', gap:6, color:p.color}}>
          <div style={{width:8, height:8, borderRadius:'50%', background:p.color}} />
          <span>{p.name}: {p.dataKey === 'vendas' || p.dataKey === 'reembolsos' ? p.value : fmt(p.value)}</span>
        </div>
      ))}
    </div>
  );
}

// Period helper
function getPeriodDates(preset) {
  const now = new Date();
  const y = now.getFullYear(), m = now.getMonth();
  switch (preset) {
    case 'mes_atual': return { start: new Date(y, m, 1).toISOString().slice(0,10), end: now.toISOString().slice(0,10) };
    case 'mes_passado': return { start: new Date(y, m-1, 1).toISOString().slice(0,10), end: new Date(y, m, 0).toISOString().slice(0,10) };
    default: return null;
  }
}

export default function Vendas() {
  const [data, setData] = useState(null);
  const [dias, setDias] = useState(30);
  const [prods, setProds] = useState([]);
  const [showFilter, setShowFilter] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [showPeriod, setShowPeriod] = useState(false);
  const [periodLabel, setPeriodLabel] = useState('Ultimo 30');
  const [dateStart, setDateStart] = useState('');
  const [dateEnd, setDateEnd] = useState('');

  // Product groups
  const [groups, setGroups] = useState([]);
  const [activeGroups, setActiveGroups] = useState([]);
  const [groupData, setGroupData] = useState({});
  const [showCreateGroup, setShowCreateGroup] = useState(false);
  const [editGroup, setEditGroup] = useState(null);
  const [newGroupName, setNewGroupName] = useState('');
  const [newGroupProds, setNewGroupProds] = useState([]);
  const [groupSearch, setGroupSearch] = useState('');
  const [groupSortBy, setGroupSortBy] = useState('faturamento');

  const load = useCallback(async () => {
    try {
      const params = { produtos: prods.join('|') };
      if (dateStart && dateEnd) {
        params.data_inicio = dateStart;
        params.data_fim = dateEnd;
      } else {
        params.dias = dias;
      }
      const d = await api.getVendasDashboard(params);
      setData(d || {});
    } catch { setData({}); }
  }, [dias, prods, dateStart, dateEnd]);

  useEffect(() => { load(); }, [load]);

  // Load groups
  useEffect(() => {
    api.getProductGroups().then(g => setGroups(g || [])).catch(() => {});
  }, []);

  // Load data for active groups (reacts to date changes)
  useEffect(() => {
    if (activeGroups.length === 0) return;
    const loadAll = async () => {
      const newData = {};
      for (const gid of activeGroups) {
        const params = {};
        if (dateStart && dateEnd) {
          params.data_inicio = dateStart;
          params.data_fim = dateEnd;
        } else {
          params.dias = dias;
        }
        newData[gid] = await api.getVendasByGroup(gid, params);
      }
      setGroupData(newData);
    };
    loadAll();
  }, [activeGroups, dias, dateStart, dateEnd]);

  const setPeriod = (d, label, start, end) => {
    if (start && end) {
      setDateStart(start);
      setDateEnd(end);
      setDias(0);
    } else {
      setDateStart('');
      setDateEnd('');
      setDias(d);
    }
    setPeriodLabel(label);
    setShowPeriod(false);
  };

  const handleImport = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const r = await api.importCSV(fd);
    alert(r.ok ? `${r.importadas} vendas importadas!` : (r.erro || 'Erro'));
    load();
    setShowImport(false);
  };

  const saveGroup = async () => {
    if (!newGroupName.trim() || !newGroupProds.length) return;
    if (editGroup) {
      await api.updateProductGroup(editGroup.id, { nome: newGroupName, produtos: newGroupProds });
    } else {
      await api.createProductGroup({ nome: newGroupName, produtos: newGroupProds });
    }
    const g = await api.getProductGroups();
    setGroups(g || []);
    setShowCreateGroup(false);
    setEditGroup(null);
    setNewGroupName('');
    setNewGroupProds([]);
    setGroupData({});
  };

  const deleteGroup = async (id) => {
    if (!confirm('Deletar grupo?')) return;
    await api.deleteProductGroup(id);
    setGroups(groups.filter(g => g.id !== id));
    setActiveGroups(activeGroups.filter(g => g !== id));
  };

  const toggleGroup = (id) => {
    setActiveGroups(prev => prev.includes(id) ? prev.filter(g => g !== id) : [...prev, id]);
  };

  if (data === null) return (
    <div style={{flex:1, display:'flex', alignItems:'center', justifyContent:'center'}}>
      <div style={{width:24, height:24, border:'2px solid var(--green)', borderTopColor:'transparent', borderRadius:'50%', animation:'spin 1s linear infinite'}} />
    </div>
  );

  const chart = (data.por_dia || []).map(d => ({ dia: d.dia?.substring(5) || '', faturamento: d.faturamento || 0, vendas: d.vendas || 0, reembolsos: d.reembolsos || 0, valor_reembolsos: Math.abs(d.valor_reembolsos || 0) }));

  // Build comparison chart data from active groups
  const comparisonData = (activeGroups.length > 0 && groups.length > 0) ? (() => {
    try {
      const items = activeGroups.map(id => {
        const g = groups.find(x => x.id === id);
        const gd = groupData[id] || {};
        return { name: g?.nome || '', faturamento: gd.faturamento || 0, vendas: gd.total_vendas || 0, id };
      }).filter(x => x.name);
      items.sort((a, b) => (b[groupSortBy] || 0) - (a[groupSortBy] || 0));
      return items;
    } catch { return []; }
  })() : [];

  const allProds = data.produtos_lista || [];
  const filteredProds = groupSearch ? allProds.filter(p => p.toLowerCase().includes(groupSearch.toLowerCase())) : allProds;

  return (
    <div className="fade-in" style={{flex:1}}>
      {/* Header */}
      <div className="page-header">
        <div>
          <h1>Visao Geral</h1>
          <p>Acompanhe suas metricas de vendas CSV + Webhook</p>
        </div>
        <div className="header-actions">
          <button className="btn btn-primary" onClick={() => setShowImport(true)}>
            <Upload size={14} /> Importar CSV
          </button>
          {/* Period dropdown */}
          <div style={{position:'relative'}}>
            <button className="btn btn-filter" onClick={() => setShowPeriod(!showPeriod)}>
              <ChevronDown size={14} /> {periodLabel}
            </button>
            {showPeriod && (
              <div className="glass fade-in" style={{position:'absolute', right:0, top:'110%', padding:8, minWidth:180, zIndex:50}}>
                {[{d:7,l:'7 Dias'},{d:14,l:'14 Dias'},{d:30,l:'Ultimo 30'},{d:90,l:'90 Dias'},{d:365,l:'1 Ano'}].map(p => (
                  <div key={p.d} onClick={() => setPeriod(p.d, p.l, null, null)} style={{padding:'8px 12px', fontSize:12, color: dias === p.d && !dateStart ? 'var(--green)' : 'var(--text-2)', cursor:'pointer', borderRadius:6, transition:'background 0.2s'}}
                    onMouseEnter={e => e.currentTarget.style.background='rgba(255,255,255,0.05)'}
                    onMouseLeave={e => e.currentTarget.style.background='transparent'}>
                    {p.l}
                  </div>
                ))}
                <div style={{borderTop:'1px solid var(--border)', margin:'4px 0'}} />
                <div onClick={() => {
                  const now = new Date();
                  const s = new Date(now.getFullYear(), now.getMonth(), 1).toISOString().slice(0,10);
                  const e = now.toISOString().slice(0,10);
                  setPeriod(0, 'Mes Atual', s, e);
                }} style={{padding:'8px 12px', fontSize:12, color:'var(--text-2)', cursor:'pointer', borderRadius:6}}
                  onMouseEnter={e => e.currentTarget.style.background='rgba(255,255,255,0.05)'}
                  onMouseLeave={e => e.currentTarget.style.background='transparent'}>
                  Mes Atual
                </div>
                <div onClick={() => {
                  const now = new Date();
                  const s = new Date(now.getFullYear(), now.getMonth()-1, 1).toISOString().slice(0,10);
                  const e = new Date(now.getFullYear(), now.getMonth(), 0).toISOString().slice(0,10);
                  setPeriod(0, 'Mes Passado', s, e);
                }} style={{padding:'8px 12px', fontSize:12, color:'var(--text-2)', cursor:'pointer', borderRadius:6}}
                  onMouseEnter={e => e.currentTarget.style.background='rgba(255,255,255,0.05)'}
                  onMouseLeave={e => e.currentTarget.style.background='transparent'}>
                  Mes Passado
                </div>
              </div>
            )}
          </div>
          {/* Date range */}
          <div style={{display:'flex', gap:4, alignItems:'center'}}>
            <input type="date" value={dateStart} onChange={e => setDateStart(e.target.value)} style={{padding:'6px 8px', fontSize:11, background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontFamily:'Inter'}} />
            <span style={{color:'var(--text-3)', fontSize:11}}>a</span>
            <input type="date" value={dateEnd} onChange={e => setDateEnd(e.target.value)} style={{padding:'6px 8px', fontSize:11, background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:6, color:'var(--text-2)', fontFamily:'Inter'}} />
          </div>
        </div>
      </div>

      {/* Import Modal */}
      {showImport && (
        <div className="modal-overlay" onClick={() => setShowImport(false)}>
          <div className="glass modal-content fade-in" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>Importar CSV da Hotmart</h2>
              <button className="modal-close" onClick={() => setShowImport(false)}><X size={18} /></button>
            </div>
            <p style={{fontSize:12, color:'var(--text-2)', marginBottom:20}}>Selecione o arquivo CSV exportado da Hotmart.</p>
            <label className="upload-area">
              <Upload size={18} /> <span style={{fontSize:14}}>Clique para selecionar arquivo</span>
              <input type="file" accept=".csv" onChange={handleImport} />
            </label>
          </div>
        </div>
      )}

      {/* Create/Edit Group Modal */}
      {showCreateGroup && (
        <div className="modal-overlay" onClick={() => { setShowCreateGroup(false); setEditGroup(null); }}>
          <div className="glass fade-in" style={{padding:32, width:520, maxHeight:'80vh', overflowY:'auto'}} onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h2>{editGroup ? 'Editar Grupo' : 'Criar Grupo'}</h2>
              <button className="modal-close" onClick={() => { setShowCreateGroup(false); setEditGroup(null); }}><X size={18} /></button>
            </div>
            <div style={{marginBottom:16}}>
              <label style={{fontSize:11, color:'var(--text-3)', display:'block', marginBottom:4}}>Nome do grupo</label>
              <input value={newGroupName} onChange={e => setNewGroupName(e.target.value)} placeholder="Ex: Livros EN" style={{width:'100%', padding:'10px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:8, color:'var(--text-1)', fontSize:13, fontFamily:'Inter'}} />
            </div>
            <div style={{marginBottom:12}}>
              <label style={{fontSize:11, color:'var(--text-3)', display:'block', marginBottom:4}}>Buscar produtos ({newGroupProds.length} selecionados)</label>
              <input value={groupSearch} onChange={e => setGroupSearch(e.target.value)} placeholder="Buscar..." style={{width:'100%', padding:'8px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:8, color:'var(--text-1)', fontSize:12, fontFamily:'Inter'}} />
            </div>
            <div style={{maxHeight:250, overflowY:'auto', display:'flex', flexDirection:'column', gap:2}}>
              {filteredProds.map(p => (
                <div key={p} onClick={() => setNewGroupProds(prev => prev.includes(p) ? prev.filter(x=>x!==p) : [...prev,p])}
                  style={{display:'flex', alignItems:'center', gap:8, padding:'6px 10px', borderRadius:6, cursor:'pointer', fontSize:12, color: newGroupProds.includes(p) ? 'var(--green)' : 'var(--text-2)', background: newGroupProds.includes(p) ? 'rgba(16,185,129,0.08)' : 'transparent', transition:'all 0.15s'}}>
                  <div style={{width:16, height:16, borderRadius:4, border: newGroupProds.includes(p) ? '2px solid var(--green)' : '2px solid var(--border)', display:'flex', alignItems:'center', justifyContent:'center', background: newGroupProds.includes(p) ? 'var(--green)' : 'transparent'}}>
                    {newGroupProds.includes(p) && <span style={{color:'white', fontSize:10, fontWeight:700}}>✓</span>}
                  </div>
                  <span className="truncate" style={{maxWidth:400}}>{p}</span>
                </div>
              ))}
            </div>
            <div style={{display:'flex', justifyContent:'flex-end', gap:8, marginTop:16}}>
              <button className="btn btn-filter" onClick={() => { setShowCreateGroup(false); setEditGroup(null); }}>Cancelar</button>
              <button className="btn" style={{background:'var(--green)', color:'white', border:'none'}} onClick={saveGroup}>{editGroup ? 'Salvar' : 'Criar Grupo'}</button>
            </div>
          </div>
        </div>
      )}

      <div style={{padding:32}}>
        {/* Stats */}
        <div className="stats-grid">
          <StatCard label="Faturamento Bruto" value={fmt(data.faturamento)} type="revenue" />
          <StatCard label="Chargebacks + Reembolsos" value={data.reembolsos || 0} type="danger" />
          <StatCard label="Taxa de Reembolso" value={(data.taxa_reembolso || 0) + '%'} type="warning" />
          <StatCard label="Vendas Aprovadas" value={data.vendas_aprovadas || 0} type="info" />
        </div>

        {/* Revenue Chart */}
        <div className="chart-section">
          <div className="glass" style={{padding:24}}>
            <div className="chart-title">Analise Financeira (USD)</div>
            {chart.length > 0 ? (<>
              <ResponsiveContainer width="100%" height={300}>
                <AreaChart data={chart}>
                  <defs>
                    <linearGradient id="gFat" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.3}/>
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0}/>
                    </linearGradient>
                    <linearGradient id="gRef" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#ef4444" stopOpacity={0.3}/>
                      <stop offset="95%" stopColor="#ef4444" stopOpacity={0}/>
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" vertical={false} />
                  <XAxis dataKey="dia" tick={{fill:'#64748b',fontSize:11}} tickLine={false} axisLine={{stroke:'rgba(255,255,255,0.06)'}} />
                  <YAxis tick={{fill:'#64748b',fontSize:11}} tickLine={false} axisLine={false} tickFormatter={v => '$'+(v>=1000?(v/1000).toFixed(1)+'k':v)} />
                  <Tooltip content={<ChartTooltip />} />
                  <Legend wrapperStyle={{paddingTop:10, fontSize:11}} />
                  <Area type="monotone" dataKey="faturamento" name="Faturamento" stroke="#10b981" fill="url(#gFat)" strokeWidth={2.5} dot={false} />
                  <Area type="monotone" dataKey="valor_reembolsos" name="Reembolsos" stroke="#ef4444" fill="url(#gRef)" strokeWidth={2} dot={false} />
                </AreaChart>
              </ResponsiveContainer>
            </>) : <div className="chart-empty">Importe um CSV para visualizar</div>}
          </div>
        </div>

        {/* Product Groups Section */}
        <div className="glass" style={{padding:24, marginBottom:24}}>
          <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:16}}>
            <div style={{display:'flex', alignItems:'center', gap:12}}>
              <div className="section-title" style={{margin:0}}>
                <Layers size={14} style={{display:'inline', marginRight:6, verticalAlign:'middle'}} />
                Grupos de Produtos
              </div>
              {groups.length > 0 && (<>
                <button onClick={() => setActiveGroups(groups.map(g => g.id))}
                  style={{padding:'3px 10px', fontSize:10, fontWeight:500, borderRadius:6, border:'none', cursor:'pointer', fontFamily:'Inter', background:'rgba(16,185,129,0.1)', color:'var(--green)'}}>
                  Selecionar todos
                </button>
                <button onClick={() => setActiveGroups([])}
                  style={{padding:'3px 10px', fontSize:10, fontWeight:500, borderRadius:6, border:'none', cursor:'pointer', fontFamily:'Inter', background:'rgba(255,255,255,0.05)', color:'var(--text-3)'}}>
                  Desmarcar todos
                </button>
              </>)}
            </div>
            <button className="btn" style={{background:'var(--green)', color:'white', border:'none', fontSize:11}}
              onClick={() => { setShowCreateGroup(true); setNewGroupName(''); setNewGroupProds([]); setEditGroup(null); setGroupSearch(''); }}>
              <Plus size={14} /> Criar Grupo
            </button>
          </div>

          {groups.length === 0 ? (
            <div style={{textAlign:'center', padding:24, color:'var(--text-3)', fontSize:13}}>
              Crie grupos de produtos para analise comparativa
            </div>
          ) : (
            <div style={{display:'flex', flexWrap:'wrap', gap:8}}>
              {groups.map(g => (
                <div key={g.id} style={{display:'flex', alignItems:'center', gap:6, padding:'8px 14px', borderRadius:10, cursor:'pointer', transition:'all 0.2s',
                  background: activeGroups.includes(g.id) ? 'rgba(16,185,129,0.12)' : 'rgba(255,255,255,0.04)',
                  border: '1px solid ' + (activeGroups.includes(g.id) ? 'rgba(16,185,129,0.3)' : 'var(--border)'),
                  color: activeGroups.includes(g.id) ? 'var(--green)' : 'var(--text-2)'}}
                  onClick={() => toggleGroup(g.id)}>
                  <Tag size={14} />
                  <span style={{fontSize:12, fontWeight:500}}>{g.nome}</span>
                  <span style={{fontSize:10, color:'var(--text-3)'}}>{g.produtos.length}p</span>
                  <Edit2 size={12} style={{marginLeft:4, opacity:0.5}} onClick={e => { e.stopPropagation(); setEditGroup(g); setNewGroupName(g.nome); setNewGroupProds([...g.produtos]); setShowCreateGroup(true); setGroupSearch(''); }} />
                  <Trash2 size={12} style={{opacity:0.5, color:'var(--red)'}} onClick={e => { e.stopPropagation(); deleteGroup(g.id); }} />
                </div>
              ))}
            </div>
          )}

          {/* Consolidated stats for selected groups */}
          {comparisonData.length > 0 && (() => {
            const totalFat = comparisonData.reduce((s, c) => s + c.faturamento, 0);
            const totalVendas = comparisonData.reduce((s, c) => s + c.vendas, 0);
            const totalReemb = activeGroups.reduce((s, id) => s + (groupData[id]?.reembolsos || 0), 0);
            const ticketMedio = totalVendas > 0 ? totalFat / totalVendas : 0;
            const taxaReemb = (totalVendas + totalReemb) > 0 ? (totalReemb / (totalVendas + totalReemb) * 100).toFixed(1) : '0.0';
            return (
              <div style={{marginTop:24, marginBottom:16}}>
                <div style={{fontSize:11, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px', marginBottom:10}}>Performance Consolidada das Seleções</div>
                <div style={{display:'grid', gridTemplateColumns:'repeat(4, 1fr)', gap:12}}>
                  <div className="glass" style={{padding:'14px 18px', borderTop:'3px solid var(--green)'}}>
                    <div style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px'}}>Faturamento Total</div>
                    <div style={{fontSize:22, fontWeight:700, color:'var(--green)', marginTop:4}}>{fmt(totalFat)}</div>
                  </div>
                  <div className="glass" style={{padding:'14px 18px', borderTop:'3px solid var(--blue)'}}>
                    <div style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px'}}>Total de Vendas</div>
                    <div style={{fontSize:22, fontWeight:700, color:'var(--text-1)', marginTop:4}}>{totalVendas.toLocaleString()}</div>
                  </div>
                  <div className="glass" style={{padding:'14px 18px', borderTop:'3px solid var(--red)'}}>
                    <div style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px'}}>Total Reembolsos</div>
                    <div style={{fontSize:22, fontWeight:700, color:'var(--red)', marginTop:4}}>{totalReemb} <span style={{fontSize:13, fontWeight:400}}>({taxaReemb}%)</span></div>
                  </div>
                  <div className="glass" style={{padding:'14px 18px', borderTop:'3px solid var(--orange)'}}>
                    <div style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px'}}>Ticket Medio</div>
                    <div style={{fontSize:22, fontWeight:700, color:'var(--orange)', marginTop:4}}>{fmt(ticketMedio)}</div>
                  </div>
                </div>
              </div>
            );
          })()}

          {/* Comparison Chart */}
          {comparisonData.length > 0 && (
            <div style={{marginTop:0}}>
              <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:16}}>
                <div style={{display:'flex', alignItems:'center', gap:12}}>
                  <div className="chart-title" style={{margin:0}}>Arena Comparativa ⚔️</div>
                  <div style={{display:'flex', gap:4}}>
                    {[{k:'faturamento',l:'Faturamento'},{k:'vendas',l:'Vendas'}].map(s => (
                      <button key={s.k} onClick={() => setGroupSortBy(s.k)}
                        style={{padding:'3px 10px', fontSize:10, fontWeight:600, borderRadius:6, border:'none', cursor:'pointer', fontFamily:'Inter',
                          background: groupSortBy === s.k ? 'var(--green)' : 'rgba(255,255,255,0.05)',
                          color: groupSortBy === s.k ? 'white' : 'var(--text-3)'}}>
                        {s.l}
                      </button>
                    ))}
                  </div>
                </div>
                <span style={{fontSize:10, color:'var(--text-3)'}}>Esquerda = Receita | Direita = Unidades</span>
              </div>
              <ResponsiveContainer width="100%" height={320}>
                <ComposedChart data={comparisonData} margin={{top:10, right:10, left:10, bottom:0}}>
                  <defs>
                    <linearGradient id="colorRev" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.8}/>
                      <stop offset="95%" stopColor="#3b82f6" stopOpacity={0.2}/>
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" vertical={false} />
                  <XAxis dataKey="name" tick={{fill:'#cbd5e1',fontSize:12}} tickLine={false} axisLine={{stroke:'rgba(255,255,255,0.1)'}} dy={10} />
                  <YAxis yAxisId="left" tick={{fill:'#3b82f6',fontSize:12}} tickLine={false} axisLine={{stroke:'rgba(255,255,255,0.1)'}} tickFormatter={v => v>=1000?(v/1000).toFixed(1)+'k':v} />
                  <YAxis yAxisId="right" orientation="right" tick={{fill:'#fbbf24',fontSize:12}} tickLine={false} axisLine={{stroke:'rgba(255,255,255,0.1)'}} />
                  <Tooltip content={<ChartTooltip />} cursor={{fill:'rgba(255,255,255,0.02)'}} />
                  <Legend wrapperStyle={{paddingTop:20}} />
                  <Bar yAxisId="left" dataKey="faturamento" name="Faturamento" fill="url(#colorRev)" radius={[4,4,0,0]} maxBarSize={60} />
                  <Line yAxisId="right" type="monotone" dataKey="vendas" name="Volume Vendas" stroke="#fbbf24" strokeWidth={3} dot={{r:4, strokeWidth:2}} activeDot={{r:6}} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Individual Group Cards */}
          {comparisonData.length > 0 && (
            <div style={{marginTop:24, display:'grid', gridTemplateColumns:'repeat(auto-fill, minmax(420px, 1fr))', gap:12}}>
              {comparisonData.map(cd => {
                const gid = cd.id;
                const g = groups.find(x => x.id === gid);
                const gd = groupData[gid] || {};
                if (!g) return null;
                const refRate = (gd.total_vendas || 0) > 0 ? ((gd.reembolsos || 0) / ((gd.total_vendas || 0) + (gd.reembolsos || 0)) * 100).toFixed(1) : '0.0';
                const produtos = (gd.por_produto || []).filter(p => p.aprovadas > 0 || p.reembolsos > 0);
                const totalFat = gd.faturamento || 0;
                return (
                  <div key={gid} className="glass" style={{padding:'14px 18px', borderLeft:'3px solid var(--green)'}}>
                    <div style={{display:'flex', alignItems:'center', gap:6, marginBottom:10}}>
                      <span style={{fontSize:13}}>📦</span>
                      <span style={{fontSize:12, fontWeight:600, color:'var(--text-1)'}}>{g.nome}</span>
                      <span style={{fontSize:10, color:'var(--text-3)', marginLeft:'auto'}}>{produtos.length} produtos</span>
                    </div>
                    <div style={{display:'flex', gap:12, marginBottom:12}}>
                      <div style={{flex:1}}>
                        <div style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px'}}>Faturamento</div>
                        <div style={{fontSize:18, fontWeight:700, color:'var(--green)', marginTop:2}}>{fmt(gd.faturamento)}</div>
                      </div>
                      <div style={{display:'flex', flexDirection:'column', gap:4, minWidth:110}}>
                        <div style={{display:'flex', justifyContent:'space-between', alignItems:'baseline'}}>
                          <span style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase'}}>Vendas</span>
                          <span style={{fontSize:13, fontWeight:600, color:'var(--text-1)'}}>{gd.total_vendas || 0}</span>
                        </div>
                        <div style={{display:'flex', justifyContent:'space-between', alignItems:'baseline'}}>
                          <span style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase'}}>Reemb.</span>
                          <span style={{fontSize:12, fontWeight:600, color:'var(--red)'}}>{gd.reembolsos || 0} <span style={{fontSize:9, fontWeight:400}}>({refRate}%)</span></span>
                        </div>
                        <div style={{display:'flex', justifyContent:'space-between', alignItems:'baseline'}}>
                          <span style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase'}}>Ticket</span>
                          <span style={{fontSize:12, fontWeight:600, color:'var(--blue)'}}>{(gd.total_vendas || 0) > 0 ? fmt((gd.faturamento || 0) / gd.total_vendas) : '-'}</span>
                        </div>
                      </div>
                    </div>
                    {/* Breakdown por produto */}
                    {produtos.length > 0 && (
                      <div style={{borderTop:'1px solid var(--border)', paddingTop:10, marginTop:4}}>
                        <div style={{fontSize:9, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px', marginBottom:8}}>Por produto</div>
                        <div style={{display:'flex', flexDirection:'column', gap:6, maxHeight:220, overflowY:'auto'}}>
                          {produtos.map((p, i) => {
                            const pct = totalFat > 0 ? (p.faturamento / totalFat * 100) : 0;
                            return (
                              <div key={i}>
                                <div style={{display:'flex', justifyContent:'space-between', alignItems:'baseline', marginBottom:2, gap:8}}>
                                  <span style={{fontSize:11, color:'var(--text-2)', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap', flex:1}} title={p.produto}>{p.produto}</span>
                                  <span style={{fontSize:10, color:'var(--text-3)', whiteSpace:'nowrap'}}>{p.aprovadas}v · {fmt(p.faturamento)} · <span style={{color:'var(--green)', fontWeight:600}}>{pct.toFixed(1)}%</span></span>
                                </div>
                                <div style={{height:5, background:'rgba(255,255,255,0.05)', borderRadius:3, overflow:'hidden'}}>
                                  <div style={{height:'100%', width:pct+'%', background:'linear-gradient(90deg, var(--green) 0%, rgba(16,185,129,0.6) 100%)', borderRadius:3}} />
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Bottom: Products + Countries */}
        <div className="bottom-grid">
          <div className="glass" style={{padding:24}}>
            <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', gap:16}}>
              <div style={{flex:1}}>
                <div className="section-title">Vendas por Produto</div>
                <div className="scroll-area">
                  {(data.por_produto||[]).length > 0 ? data.por_produto.slice(0,15).map((p,i) => (
                    <div key={i} className="product-row">
                      <span className="product-name">{p.produto}</span>
                      <div className="product-stats">
                        <span className="count">{p.aprovadas} vendas</span>
                        <span className="revenue">{fmt(p.faturamento)}</span>
                      </div>
                    </div>
                  )) : <div className="chart-empty">Sem dados</div>}
                </div>
              </div>
              {(data.por_produto||[]).length > 0 && (() => {
                const COLORS = ['#10b981','#3b82f6','#8b5cf6','#f59e0b','#ef4444','#06b6d4','#ec4899','#84cc16','#f97316','#6366f1'];
                const top = data.por_produto.slice(0,8);
                const totalVendas = top.reduce((s,p) => s + (p.aprovadas||0), 0);
                const pieData = top.map(p => ({name: p.produto.length > 25 ? p.produto.substring(0,25)+'...' : p.produto, value: p.aprovadas || 0}));
                return (
                  <div style={{minWidth:200}}>
                    <ResponsiveContainer width={200} height={200}>
                      <PieChart>
                        <Pie data={pieData} cx="50%" cy="50%" innerRadius={55} outerRadius={85} dataKey="value" paddingAngle={2} strokeWidth={0}>
                          {pieData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                        </Pie>
                        <Tooltip content={({active, payload}) => active && payload?.[0] ? (
                          <div className="glass" style={{padding:'8px 12px', fontSize:11, borderRadius:8}}>
                            <div style={{color:'var(--text-2)'}}>{payload[0].name}</div>
                            <div style={{fontWeight:600, color:payload[0].payload.fill}}>{payload[0].value} vendas ({totalVendas > 0 ? (payload[0].value/totalVendas*100).toFixed(1) : 0}%)</div>
                          </div>
                        ) : null} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                );
              })()}
            </div>
          </div>
          <div className="glass" style={{padding:24}}>
            <div style={{display:'flex', justifyContent:'space-between', alignItems:'flex-start', gap:16}}>
              <div style={{flex:1}}>
                <div className="section-title">Vendas por País</div>
                <div className="scroll-area">
                  {(data.por_pais||[]).length > 0 ? data.por_pais.map((p,i) => {
                    const max = data.por_pais[0]?.total || 1;
                    return (
                      <div key={i} className="country-row">
                        <span className="country-name">{p.pais}</span>
                        <div className="country-bar"><div className="country-bar-fill" style={{width:(p.total/max*100)+'%'}} /></div>
                        <span className="country-count">{p.total}</span>
                        <span className="country-revenue">{fmt(p.faturamento)}</span>
                      </div>
                    );
                  }) : <div className="chart-empty">Sem dados</div>}
                </div>
              </div>
              {(data.por_pais||[]).length > 0 && (() => {
                const COLORS = ['#10b981','#3b82f6','#8b5cf6','#f59e0b','#ef4444','#06b6d4','#ec4899','#84cc16','#f97316','#6366f1'];
                const top = data.por_pais.slice(0,8);
                const totalPais = top.reduce((s,p) => s + (p.total||0), 0);
                const pieData = top.map(p => ({name: p.pais, value: p.total || 0}));
                return (
                  <div style={{minWidth:200}}>
                    <ResponsiveContainer width={200} height={200}>
                      <PieChart>
                        <Pie data={pieData} cx="50%" cy="50%" innerRadius={55} outerRadius={85} dataKey="value" paddingAngle={2} strokeWidth={0}>
                          {pieData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                        </Pie>
                        <Tooltip content={({active, payload}) => active && payload?.[0] ? (
                          <div className="glass" style={{padding:'8px 12px', fontSize:11, borderRadius:8}}>
                            <div style={{color:'var(--text-2)'}}>{payload[0].name}</div>
                            <div style={{fontWeight:600, color:payload[0].payload.fill}}>{payload[0].value} vendas ({totalPais > 0 ? (payload[0].value/totalPais*100).toFixed(1) : 0}%)</div>
                          </div>
                        ) : null} />
                      </PieChart>
                    </ResponsiveContainer>
                  </div>
                );
              })()}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
