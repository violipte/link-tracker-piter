import React, { useState, useEffect, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api';
import { Plus, X, Pencil, Trash2, BarChart3, LineChart } from 'lucide-react';
import { LineChart as RLineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, ComposedChart, Bar, Area } from 'recharts';

const fmt = (v) => 'US$ ' + (v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtNum = (v) => (v || 0).toLocaleString('en-US');
const fmtDate = (d) => {
  if (!d) return '-';
  if (/^\d{4}-\d{2}-\d{2}/.test(d)) {
    const p = d.substring(0, 10).split('-');
    return `${p[2]}/${p[1]}`;
  }
  return d;
};

const modalOverlayStyle = { position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, background: 'rgba(0,0,0,0.7)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 9999 };
const modalBoxStyle = { background: '#121826', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 16, position: 'relative', zIndex: 10000 };

const LINE_COLORS = ['#10b981', '#3b82f6', '#f59e0b', '#ef4444', '#8b5cf6', '#ec4899', '#06b6d4', '#84cc16'];

const PERIODS = [{v:7,l:'7d'},{v:14,l:'14d'},{v:30,l:'30d'},{v:60,l:'60d'},{v:90,l:'90d'}];

export default function LinksAnalysis({ allLinks, dias: parentDias }) {
  const [mode, setMode] = useState('slugs'); // 'slugs' ou 'grupos'
  const [dias, setDias] = useState(parentDias || 30);

  // --- Modo A: slugs individuais ---
  const [selectedSlugs, setSelectedSlugs] = useState([]);
  const [slugSearch, setSlugSearch] = useState('');
  const [slugDetails, setSlugDetails] = useState({}); // {slug: [{dia, cliques, vendas, receita}, ...]}

  const loadSlugDetails = useCallback(async (slug) => {
    const link = allLinks.find(l => l.slug === slug);
    if (!link) return;
    const d = await api.getLinkDetail(link.id, dias);
    // Backend provavelmente não tem por_dia; vou derivar do detail se houver
    setSlugDetails(prev => ({ ...prev, [slug]: d?.por_dia || [] }));
  }, [allLinks, dias]);

  useEffect(() => {
    selectedSlugs.forEach(s => { if (!slugDetails[s]) loadSlugDetails(s); });
  }, [selectedSlugs, loadSlugDetails]);

  const toggleSlug = (slug) => {
    setSelectedSlugs(prev => prev.includes(slug) ? prev.filter(s => s !== slug) : [...prev, slug]);
  };

  // Monta dataset unificado para o chart de linha
  const slugChartData = (() => {
    const allDates = new Set();
    selectedSlugs.forEach(s => (slugDetails[s] || []).forEach(d => allDates.add(d.dia)));
    const sorted = [...allDates].sort();
    return sorted.map(dia => {
      const row = { dia: fmtDate(dia) };
      selectedSlugs.forEach(s => {
        const d = (slugDetails[s] || []).find(x => x.dia === dia);
        row[s] = d ? (d.cliques || 0) : 0;
      });
      return row;
    });
  })();

  // --- Modo B: grupos personalizados ---
  const [groups, setGroups] = useState([]);
  const [groupStats, setGroupStats] = useState({}); // {gid: stats}
  const [activeGroupIds, setActiveGroupIds] = useState([]);
  const [showGroupModal, setShowGroupModal] = useState(false);
  const [editingGroup, setEditingGroup] = useState(null);
  const [form, setForm] = useState({ nome: '', padrao: '', slugs_extras: [], slugs_excluidos: [] });
  const [extraInput, setExtraInput] = useState('');
  const [excludeInput, setExcludeInput] = useState('');

  const loadGroups = async () => {
    const gs = await api.getLinkGroups();
    setGroups(gs || []);
  };

  useEffect(() => { if (mode === 'grupos') loadGroups(); }, [mode]);

  useEffect(() => {
    activeGroupIds.forEach(async gid => {
      if (!groupStats[gid]) {
        const s = await api.getLinkGroupStats(gid, dias);
        setGroupStats(prev => ({ ...prev, [gid]: s }));
      }
    });
  }, [activeGroupIds, dias]);

  // Recarrega stats quando dias muda
  useEffect(() => { setGroupStats({}); setSlugDetails({}); }, [dias]);

  const toggleGroup = (gid) => {
    setActiveGroupIds(prev => prev.includes(gid) ? prev.filter(id => id !== gid) : [...prev, gid]);
  };

  const openCreate = () => {
    setEditingGroup(null);
    setForm({ nome: '', padrao: '', slugs_extras: [], slugs_excluidos: [] });
    setExtraInput(''); setExcludeInput('');
    setShowGroupModal(true);
  };

  const openEdit = (g) => {
    setEditingGroup(g);
    setForm({ nome: g.nome, padrao: g.padrao || '', slugs_extras: [...(g.slugs_extras || [])], slugs_excluidos: [...(g.slugs_excluidos || [])] });
    setExtraInput(''); setExcludeInput('');
    setShowGroupModal(true);
  };

  const saveGroup = async () => {
    if (!form.nome.trim()) { alert('Informe o nome do grupo'); return; }
    if (editingGroup) {
      await api.updateLinkGroup(editingGroup.id, form);
    } else {
      await api.createLinkGroup(form);
    }
    setShowGroupModal(false);
    setGroupStats({});
    loadGroups();
  };

  const deleteGroup = async (g) => {
    if (!confirm(`Deletar grupo "${g.nome}"?`)) return;
    await api.deleteLinkGroup(g.id);
    setActiveGroupIds(prev => prev.filter(id => id !== g.id));
    loadGroups();
  };

  const addExtra = () => {
    const s = extraInput.trim();
    if (!s) return;
    if (!form.slugs_extras.includes(s)) setForm({ ...form, slugs_extras: [...form.slugs_extras, s] });
    setExtraInput('');
  };
  const addExclude = () => {
    const s = excludeInput.trim();
    if (!s) return;
    if (!form.slugs_excluidos.includes(s)) setForm({ ...form, slugs_excluidos: [...form.slugs_excluidos, s] });
    setExcludeInput('');
  };

  const filteredLinks = allLinks.filter(l =>
    !slugSearch || l.slug.toLowerCase().includes(slugSearch.toLowerCase()) || (l.titulo || '').toLowerCase().includes(slugSearch.toLowerCase())
  ).slice(0, 200);

  return (
    <div className="glass" style={{ padding: 20, marginBottom: 16 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <BarChart3 size={14} style={{ color: 'var(--green)' }} />
          <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-2)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Análise de Links</span>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <div style={{ display: 'flex', gap: 2, background: 'rgba(255,255,255,0.04)', borderRadius: 6, padding: 2 }}>
            {PERIODS.map(p => (
              <button key={p.v} onClick={() => setDias(p.v)}
                style={{ padding: '4px 10px', borderRadius: 4, fontSize: 10, fontWeight: 600, border: 'none', cursor: 'pointer', fontFamily: 'Inter',
                  background: dias === p.v ? 'rgba(16,185,129,0.2)' : 'transparent', color: dias === p.v ? 'var(--green)' : 'var(--text-3)' }}>
                {p.l}
              </button>
            ))}
          </div>
          <div style={{ display: 'flex', gap: 4, background: 'rgba(255,255,255,0.04)', borderRadius: 8, padding: 3 }}>
            <button onClick={() => setMode('slugs')} style={{ padding: '5px 12px', borderRadius: 6, fontSize: 11, fontWeight: 600, background: mode === 'slugs' ? 'var(--green)' : 'transparent', color: mode === 'slugs' ? 'white' : 'var(--text-3)', border: 'none', cursor: 'pointer', fontFamily: 'Inter' }}><LineChart size={11} style={{ verticalAlign: 'middle', marginRight: 4 }} /> Slugs individuais</button>
            <button onClick={() => setMode('grupos')} style={{ padding: '5px 12px', borderRadius: 6, fontSize: 11, fontWeight: 600, background: mode === 'grupos' ? 'var(--green)' : 'transparent', color: mode === 'grupos' ? 'white' : 'var(--text-3)', border: 'none', cursor: 'pointer', fontFamily: 'Inter' }}>Grupos personalizados</button>
          </div>
        </div>
      </div>

      {mode === 'slugs' && (
        <div>
          <div style={{ display: 'flex', gap: 8, marginBottom: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <input value={slugSearch} onChange={e => setSlugSearch(e.target.value)} placeholder="Buscar slug ou titulo..."
              style={{ flex: 1, minWidth: 200, padding: '7px 10px', background: 'rgba(255,255,255,0.05)', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-1)', fontSize: 11, fontFamily: 'Inter' }} />
            <span style={{ fontSize: 11, color: 'var(--text-3)' }}>{selectedSlugs.length} selecionados</span>
            {selectedSlugs.length > 0 && (
              <button onClick={() => setSelectedSlugs([])} style={{ fontSize: 10, padding: '4px 10px', background: 'rgba(239,68,68,0.08)', border: '1px solid rgba(239,68,68,0.2)', color: 'var(--red)', borderRadius: 5, cursor: 'pointer', fontFamily: 'Inter' }}>Limpar</button>
            )}
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, maxHeight: 120, overflowY: 'auto', marginBottom: 12, padding: 6, background: 'rgba(255,255,255,0.02)', borderRadius: 6 }}>
            {filteredLinks.map(l => (
              <button key={l.id} onClick={() => toggleSlug(l.slug)}
                style={{ padding: '3px 8px', fontSize: 10, borderRadius: 5, cursor: 'pointer', fontFamily: 'Inter',
                  background: selectedSlugs.includes(l.slug) ? 'rgba(16,185,129,0.2)' : 'rgba(255,255,255,0.04)',
                  border: '1px solid ' + (selectedSlugs.includes(l.slug) ? 'var(--green)' : 'var(--border)'),
                  color: selectedSlugs.includes(l.slug) ? 'var(--green)' : 'var(--text-2)' }}>
                /{l.slug}
              </button>
            ))}
          </div>
          {selectedSlugs.length > 0 && slugChartData.length > 0 ? (
            <div style={{ height: 320, marginTop: 10 }}>
              <ResponsiveContainer width="100%" height="100%">
                <RLineChart data={slugChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                  <XAxis dataKey="dia" stroke="var(--text-3)" style={{ fontSize: 10 }} />
                  <YAxis stroke="var(--text-3)" style={{ fontSize: 10 }} />
                  <Tooltip contentStyle={{ background: '#121826', border: '1px solid var(--border)', borderRadius: 8, fontSize: 11 }} />
                  <Legend wrapperStyle={{ fontSize: 10 }} />
                  {selectedSlugs.map((s, i) => (
                    <Line key={s} type="monotone" dataKey={s} stroke={LINE_COLORS[i % LINE_COLORS.length]} strokeWidth={2} dot={{ r: 3 }} />
                  ))}
                </RLineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div style={{ textAlign: 'center', padding: 32, color: 'var(--text-3)', fontSize: 12 }}>
              Selecione um ou mais slugs acima para comparar a evolução de cliques ao longo do tempo.
            </div>
          )}
        </div>
      )}

      {mode === 'grupos' && (
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 12, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 11, color: 'var(--text-3)', marginRight: 4 }}>Grupos:</span>
            {groups.map(g => (
              <div key={g.id}
                style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '4px 8px', borderRadius: 6,
                  background: activeGroupIds.includes(g.id) ? 'rgba(16,185,129,0.12)' : 'rgba(255,255,255,0.04)',
                  border: '1px solid ' + (activeGroupIds.includes(g.id) ? 'rgba(16,185,129,0.3)' : 'var(--border)') }}>
                <span onClick={() => toggleGroup(g.id)} style={{ fontSize: 11, color: activeGroupIds.includes(g.id) ? 'var(--green)' : 'var(--text-2)', cursor: 'pointer', fontWeight: 500 }}>
                  {g.nome} <span style={{ fontSize: 9, opacity: 0.7 }}>{g.slugs_resolvidos?.length || 0}p</span>
                </span>
                <button onClick={() => openEdit(g)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-3)', padding: 0, fontSize: 10 }}><Pencil size={11} /></button>
                <button onClick={() => deleteGroup(g)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--red)', padding: 0, fontSize: 10 }}><Trash2 size={11} /></button>
              </div>
            ))}
            <button onClick={openCreate} style={{ padding: '4px 10px', fontSize: 10, background: 'var(--green)', color: 'white', border: 'none', borderRadius: 5, cursor: 'pointer', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 4, fontFamily: 'Inter' }}><Plus size={11} /> Criar Grupo</button>
          </div>

          {activeGroupIds.length === 0 && (
            <div style={{ textAlign: 'center', padding: 32, color: 'var(--text-3)', fontSize: 12 }}>
              Selecione um ou mais grupos acima para ver a análise.
            </div>
          )}

          {activeGroupIds.length > 0 && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(420px, 1fr))', gap: 12 }}>
              {activeGroupIds.map(gid => {
                const g = groups.find(x => x.id === gid);
                const s = groupStats[gid];
                if (!g) return null;
                if (!s) return <div key={gid} className="glass" style={{ padding: 16, fontSize: 11, color: 'var(--text-3)' }}>Carregando "{g.nome}"...</div>;
                const slugs = (s.por_slug || []).filter(p => p.cliques > 0 || p.vendas > 0 || p.reembolsos > 0);
                const totalReceita = s.total_receita || 0;
                const totalVendas = s.total_vendas || 0;
                const ticket = totalVendas > 0 ? totalReceita / totalVendas : 0;
                const refRate = (totalVendas + (s.total_reembolsos || 0)) > 0 ? ((s.total_reembolsos || 0) / (totalVendas + (s.total_reembolsos || 0)) * 100).toFixed(1) : '0.0';
                return (
                  <div key={gid} className="glass" style={{ padding: '14px 18px', borderLeft: '3px solid var(--green)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 10 }}>
                      <span style={{ fontSize: 13 }}>🔗</span>
                      <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-1)' }}>{g.nome}</span>
                      <span style={{ fontSize: 10, color: 'var(--text-3)', marginLeft: 'auto' }}>{(g.slugs_resolvidos || []).length} links</span>
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginBottom: 12 }}>
                      <div>
                        <div style={{ fontSize: 9, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Receita</div>
                        <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--green)', marginTop: 2 }}>{fmt(totalReceita)}</div>
                      </div>
                      <div>
                        <div style={{ fontSize: 9, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Cliques</div>
                        <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-1)', marginTop: 2 }}>{fmtNum(s.total_cliques || 0)}</div>
                      </div>
                      <div>
                        <div style={{ fontSize: 9, color: 'var(--text-3)', textTransform: 'uppercase' }}>Vendas</div>
                        <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-1)' }}>{totalVendas} · <span style={{ fontSize: 10, color: 'var(--blue)' }}>ticket {fmt(ticket)}</span></div>
                      </div>
                      <div>
                        <div style={{ fontSize: 9, color: 'var(--text-3)', textTransform: 'uppercase' }}>Reembolsos</div>
                        <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--red)' }}>{s.total_reembolsos || 0} <span style={{ fontSize: 9, fontWeight: 400 }}>({refRate}%)</span></div>
                      </div>
                    </div>
                    {(s.por_dia || []).length > 0 && (
                      <div style={{ borderTop: '1px solid var(--border)', paddingTop: 10, marginBottom: 10 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                          <div style={{ fontSize: 9, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>Evolução ({dias}d)</div>
                          <div style={{ fontSize: 9, color: 'var(--text-3)' }}>Esq=Receita · Dir=Cliques</div>
                        </div>
                        <div style={{ height: 180 }}>
                          <ResponsiveContainer width="100%" height="100%">
                            <ComposedChart data={(s.por_dia || []).map(d => ({...d, dia: fmtDate(d.dia)}))} margin={{ top: 5, right: 10, left: -10, bottom: 0 }}>
                              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
                              <XAxis dataKey="dia" stroke="var(--text-3)" style={{ fontSize: 9 }} tick={{ fontSize: 9 }} />
                              <YAxis yAxisId="left" stroke="#10b981" style={{ fontSize: 9 }} tick={{ fontSize: 9 }} tickFormatter={v => v >= 1000 ? (v/1000).toFixed(1)+'k' : v} />
                              <YAxis yAxisId="right" orientation="right" stroke="#f59e0b" style={{ fontSize: 9 }} tick={{ fontSize: 9 }} />
                              <Tooltip contentStyle={{ background: '#121826', border: '1px solid var(--border)', borderRadius: 6, fontSize: 10 }}
                                formatter={(v, name) => name === 'Receita' ? fmt(v) : v}
                              />
                              <Legend wrapperStyle={{ fontSize: 9 }} />
                              <Bar yAxisId="left" dataKey="receita" name="Receita" fill="#10b981" radius={[3, 3, 0, 0]} />
                              <Line yAxisId="right" type="monotone" dataKey="cliques" name="Cliques" stroke="#f59e0b" strokeWidth={2} dot={{ r: 2 }} />
                            </ComposedChart>
                          </ResponsiveContainer>
                        </div>
                      </div>
                    )}
                    {slugs.length > 0 && (
                      <div style={{ borderTop: '1px solid var(--border)', paddingTop: 10 }}>
                        <div style={{ fontSize: 9, color: 'var(--text-3)', textTransform: 'uppercase', letterSpacing: '0.5px', marginBottom: 8 }}>Por link</div>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 6, maxHeight: 220, overflowY: 'auto' }}>
                          {slugs.sort((a, b) => (b.receita || 0) - (a.receita || 0)).map((p, i) => {
                            const pct = totalReceita > 0 ? (p.receita / totalReceita * 100) : 0;
                            return (
                              <div key={i}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 2, gap: 8 }}>
                                  <span style={{ fontSize: 10, color: 'var(--text-2)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1 }} title={p.slug}>/{p.slug}</span>
                                  <span style={{ fontSize: 10, color: 'var(--text-3)', whiteSpace: 'nowrap' }}>{p.cliques}cl · {p.vendas}v · {fmt(p.receita)} · <span style={{ color: 'var(--green)', fontWeight: 600 }}>{pct.toFixed(1)}%</span></span>
                                </div>
                                <div style={{ height: 5, background: 'rgba(255,255,255,0.05)', borderRadius: 3, overflow: 'hidden' }}>
                                  <div style={{ height: '100%', width: pct + '%', background: 'linear-gradient(90deg, var(--green) 0%, rgba(16,185,129,0.6) 100%)', borderRadius: 3 }} />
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
      )}

      {/* Modal criar/editar grupo */}
      {showGroupModal && createPortal(
        <div style={modalOverlayStyle} onClick={() => setShowGroupModal(false)}>
          <div style={{ ...modalBoxStyle, width: 560, padding: 28, maxHeight: '90vh', overflowY: 'auto' }} onClick={e => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 18 }}>
              <h2 style={{ fontSize: 15, fontWeight: 600, color: '#e6edf3' }}>{editingGroup ? 'Editar Grupo' : 'Criar Grupo de Links'}</h2>
              <button onClick={() => setShowGroupModal(false)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#8b949e', fontSize: 16 }}>✕</button>
            </div>

            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 10, color: '#8b949e', display: 'block', marginBottom: 3 }}>Nome</label>
              <input value={form.nome} onChange={e => setForm({ ...form, nome: e.target.value })} placeholder="ex: Remarketing, Whispers EN"
                style={{ width: '100%', padding: '8px 10px', background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 6, color: '#e6edf3', fontSize: 12, fontFamily: 'Inter' }} />
            </div>

            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 10, color: '#8b949e', display: 'block', marginBottom: 3 }}>Padrão (use * como wildcard)</label>
              <input value={form.padrao} onChange={e => setForm({ ...form, padrao: e.target.value })} placeholder="ex: *-rmk, whispers-from-arcturus-*"
                style={{ width: '100%', padding: '8px 10px', background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 6, color: '#e6edf3', fontSize: 12, fontFamily: 'Inter' }} />
              <div style={{ fontSize: 9, color: '#8b949e', marginTop: 4 }}>Novos slugs que baterem nesse padrão entram automaticamente no grupo.</div>
            </div>

            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 10, color: '#8b949e', display: 'block', marginBottom: 3 }}>Incluir slugs extras (não previstos no padrão)</label>
              <div style={{ display: 'flex', gap: 4, marginBottom: 6 }}>
                <input value={extraInput} onChange={e => setExtraInput(e.target.value)} onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), addExtra())} placeholder="slug-exato"
                  style={{ flex: 1, padding: '7px 10px', background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 6, color: '#e6edf3', fontSize: 11, fontFamily: 'Inter' }} />
                <button onClick={addExtra} style={{ padding: '6px 12px', background: 'var(--green)', color: 'white', border: 'none', borderRadius: 6, fontSize: 11, cursor: 'pointer', fontWeight: 600, fontFamily: 'Inter' }}>Adicionar</button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {form.slugs_extras.map(s => (
                  <span key={s} style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '3px 8px', borderRadius: 5, fontSize: 10, background: 'rgba(16,185,129,0.1)', color: 'var(--green)', border: '1px solid rgba(16,185,129,0.2)' }}>
                    {s} <button onClick={() => setForm({ ...form, slugs_extras: form.slugs_extras.filter(x => x !== s) })} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--green)', padding: 0, display: 'flex' }}><X size={10} /></button>
                  </span>
                ))}
              </div>
            </div>

            <div style={{ marginBottom: 16 }}>
              <label style={{ fontSize: 10, color: '#8b949e', display: 'block', marginBottom: 3 }}>Excluir slugs (remove do grupo mesmo se baterem no padrão)</label>
              <div style={{ display: 'flex', gap: 4, marginBottom: 6 }}>
                <input value={excludeInput} onChange={e => setExcludeInput(e.target.value)} onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), addExclude())} placeholder="slug-exato"
                  style={{ flex: 1, padding: '7px 10px', background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 6, color: '#e6edf3', fontSize: 11, fontFamily: 'Inter' }} />
                <button onClick={addExclude} style={{ padding: '6px 12px', background: 'rgba(239,68,68,0.15)', color: 'var(--red)', border: '1px solid rgba(239,68,68,0.3)', borderRadius: 6, fontSize: 11, cursor: 'pointer', fontWeight: 600, fontFamily: 'Inter' }}>Excluir</button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {form.slugs_excluidos.map(s => (
                  <span key={s} style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '3px 8px', borderRadius: 5, fontSize: 10, background: 'rgba(239,68,68,0.1)', color: 'var(--red)', border: '1px solid rgba(239,68,68,0.2)' }}>
                    {s} <button onClick={() => setForm({ ...form, slugs_excluidos: form.slugs_excluidos.filter(x => x !== s) })} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--red)', padding: 0, display: 'flex' }}><X size={10} /></button>
                  </span>
                ))}
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button className="btn btn-filter" onClick={() => setShowGroupModal(false)}>Cancelar</button>
              <button className="btn" style={{ background: '#10b981', color: 'white', border: 'none' }} onClick={saveGroup}>{editingGroup ? 'Salvar' : 'Criar'}</button>
            </div>
          </div>
        </div>,
        document.body)
      }
    </div>
  );
}
