import React, { useState, useEffect, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api';
import { Plus, Check, Trash2, Layers, Tag, Edit2, FolderPlus, X } from 'lucide-react';
import LinksAnalysis from './LinksAnalysis';

const modalOverlayStyle = {position:'fixed',top:0,left:0,right:0,bottom:0,background:'rgba(0,0,0,0.7)',display:'flex',alignItems:'center',justifyContent:'center',zIndex:9999};
const modalBoxStyle = {background:'#121826',border:'1px solid rgba(255,255,255,0.08)',borderRadius:16,position:'relative',zIndex:10000};

const fmt = (v) => 'US$ ' + (v || 0).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2});
const fmtNum = (v) => (v || 0).toLocaleString('en-US');
const fmtDate = (d) => {
  if (!d) return '-';
  if (/^\d{4}-\d{2}-\d{2}$/.test(d)) { const [y,m,day] = d.split('-'); return `${day}/${m}/${y}`; }
  try { return new Date(d).toLocaleDateString('pt-BR'); } catch { return d; }
};
const convBadge = (v) => {
  const color = v >= 2 ? 'var(--green)' : v >= 1 ? 'var(--orange)' : 'var(--red)';
  const bg = v >= 2 ? 'rgba(16,185,129,0.15)' : v >= 1 ? 'rgba(245,158,11,0.15)' : 'rgba(239,68,68,0.15)';
  return <span style={{padding:'2px 8px', borderRadius:10, fontSize:11, fontWeight:600, color, background:bg}}>{v}%</span>;
};

const ctxItemStyle = {display:'flex', alignItems:'center', gap:8, padding:'8px 14px', fontSize:12, color:'var(--text-1)', cursor:'pointer', transition:'background 0.1s'};
const ctxSubStyle = {display:'flex', alignItems:'center', gap:6, padding:'5px 14px', fontSize:11, color:'var(--text-2)', cursor:'pointer', transition:'background 0.1s'};

export default function Links() {
  const [links, setLinks] = useState([]);
  const [dias, setDias] = useState(30);
  const [busca, setBusca] = useState('');
  const [grupo, setGrupo] = useState('');
  const [ordenar, setOrdenar] = useState('cliques');
  const [expandedId, setExpandedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [copied, setCopied] = useState(null);

  // Modals
  const [showModal, setShowModal] = useState(false);
  const [editId, setEditId] = useState(null);
  const [form, setForm] = useState({slug:'', url_destino:'', titulo:'', grupo:'', data_postagem:'', repassar_params:1});
  const [showBulk, setShowBulk] = useState(false);
  const [sortCol, setSortCol] = useState('cliques');
  const [sortDir, setSortDir] = useState('desc');
  const [collapsedFolders, setCollapsedFolders] = useState({});
  const [showAnalysis, setShowAnalysis] = useState(false);

  // Context menu
  const [ctxMenu, setCtxMenu] = useState(null); // {x, y, type, data}

  // Bulk state
  const [bulkRows, setBulkRows] = useState([{slug:'',titulo:'',url:'',source:''}]);
  const [bulkGrupo, setBulkGrupo] = useState('');
  const [bulkData, setBulkData] = useState('');
  const [bulkSufixo, setBulkSufixo] = useState('');
  const [bulkSourceAll, setBulkSourceAll] = useState('');

  // Templates
  const [templateNames, setTemplateNames] = useState([]);
  const [selectedTemplate, setSelectedTemplate] = useState('');

  // Pastas/Grupos
  const [folders, setFolders] = useState(null);

  const load = useCallback(async () => {
    const params = {dias, ordenar, ordem:'desc'};
    if (busca) params.busca = busca;
    if (grupo) params.grupo = grupo;
    const data = await api.getLinksEnriched(params);
    setLinks(data || []);
  }, [dias, busca, grupo, ordenar]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { api.getPastas().then(setFolders); }, []);

  const grupos = [...new Set(links.map(l => l.grupo).filter(Boolean))];

  const toggleExpand = async (id) => {
    if (expandedId === id) { setExpandedId(null); setDetail(null); return; }
    setExpandedId(id);
    setDetail(null);
    const d = await api.getLinkDetail(id, dias);
    setDetail(d);
  };

  const copySlug = (slug) => {
    navigator.clipboard.writeText(window.location.origin + '/' + slug);
    setCopied(slug);
    setTimeout(() => setCopied(null), 1500);
  };

  // Single link CRUD
  const openCreate = () => { setEditId(null); setForm({slug:'',url_destino:'',titulo:'',grupo:'',data_postagem:'',repassar_params:1}); setShowModal(true); };
  const openEdit = async (id) => {
    const all = await api.getLinks();
    const link = all.find(l => l.id === id);
    if (!link) return;
    setEditId(id);
    setForm({slug:link.slug, url_destino:link.url_destino, titulo:link.titulo||'', grupo:link.grupo||'', data_postagem:link.data_postagem||'', repassar_params:link.repassar_params});
    setShowModal(true);
  };
  const saveLink = async () => {
    if (editId) await api.updateLink(editId, form);
    else await api.createLink(form);
    setShowModal(false); load();
  };
  const deleteLink = async (id, slug) => { if (!confirm(`Deletar /${slug}?`)) return; await api.deleteLink(id); load(); };

  // Bulk
  const openBulk = async () => {
    setShowBulk(true);
    setBulkSufixo(''); setBulkSourceAll(''); setBulkData('');
    const tn = await api.getTemplateNames();
    setTemplateNames(tn?.nomes || []);
    if (bulkRows.length < 2) setBulkRows([{slug:'',titulo:'',url:'',source:''},{slug:'',titulo:'',url:'',source:''},{slug:'',titulo:'',url:'',source:''}]);
  };

  const addBulkRow = () => setBulkRows([...bulkRows, {slug:'',titulo:'',url:'',source:''}]);
  const removeBulkRow = (i) => setBulkRows(bulkRows.filter((_,idx) => idx !== i));
  const updateBulkRow = (i, key, val) => { const rows = [...bulkRows]; rows[i][key] = val; setBulkRows(rows); };

  const applySourceAll = () => { setBulkRows(bulkRows.map(r => ({...r, source: bulkSourceAll}))); };

  const loadTemplate = async () => {
    if (!selectedTemplate) return;
    const items = await api.getTemplate(selectedTemplate);
    if (items?.length) {
      setBulkRows(items.map(t => ({slug: t.slug_base, titulo: t.titulo, url: t.url_destino, source:''})));
      if (items[0].grupo) setBulkGrupo(items[0].grupo);
    }
  };

  const saveTemplate = async () => {
    const nome = prompt('Nome do template:');
    if (!nome) return;
    const templates = bulkRows.filter(r => r.slug).map(r => ({slug_base: r.slug, titulo: r.titulo, url_destino: r.url, grupo: bulkGrupo}));
    await api.saveTemplate(nome, templates);
    const tn = await api.getTemplateNames();
    setTemplateNames(tn?.nomes || []);
    setSelectedTemplate(nome);
    alert('Template salvo!');
  };

  const deleteTemplate = async () => {
    if (!selectedTemplate || !confirm(`Deletar template "${selectedTemplate}"?`)) return;
    await api.deleteTemplate(selectedTemplate);
    const tn = await api.getTemplateNames();
    setTemplateNames(tn?.nomes || []);
    setSelectedTemplate('');
  };

  const saveBulk = async () => {
    const linksToCreate = bulkRows.filter(r => r.slug && r.url).map(r => ({
      slug: r.slug + (bulkSufixo ? '-' + bulkSufixo : ''),
      url_destino: r.url,
      titulo: r.titulo,
      data_postagem: bulkData,
    }));
    if (!linksToCreate.length) return;
    const resp = await api.bulkCreate({modo:'manual', links: linksToCreate, grupo: bulkGrupo});
    if (resp?.ok) {
      if (resp.erros?.length) {
        alert(`${resp.criados} criados, ${resp.erros.length} duplicados: ${resp.erros.join(', ')}`);
      } else {
        alert(`${resp.criados} links criados!`);
        setShowBulk(false);
      }
      load();
    }
  };

  // Folder groups in sidebar
  const gruposSoltos = folders?.grupos_soltos || [];
  const pastas = folders?.pastas || [];

  // Context menu actions
  const showCtx = (e, type, data) => { e.preventDefault(); e.stopPropagation(); setCtxMenu({x: e.clientX, y: e.clientY, type, data}); };
  const hideCtx = () => setCtxMenu(null);

  const ctxCreateFolder = async (parentId) => {
    hideCtx();
    const nome = prompt('Nome da pasta:');
    if (!nome) return;
    await api.createPasta({nome, parent_id: parentId || null});
    api.getPastas().then(setFolders);
  };
  const ctxRenameFolder = async (id, current) => {
    hideCtx();
    const nome = prompt('Novo nome:', current);
    if (!nome || nome === current) return;
    await api.renamePasta(id, nome);
    api.getPastas().then(setFolders);
  };
  const ctxDeleteFolder = async (id, nome) => {
    hideCtx();
    if (!confirm(`Deletar pasta "${nome}"?`)) return;
    await api.deletePasta(id);
    api.getPastas().then(setFolders);
  };
  const ctxMoveGrupoToFolder = async (folderId, grupoName) => {
    hideCtx();
    await api.moverParaPasta(folderId, {grupo: grupoName});
    api.getPastas().then(setFolders);
    load();
  };
  const ctxRemoveFromFolder = async (grupoName) => {
    hideCtx();
    await api.moverParaPasta(0, {grupo: grupoName});
    api.getPastas().then(setFolders);
    load();
  };

  const PERIODS = [{v:7,l:'7d'},{v:30,l:'30d'},{v:90,l:'90d'}];

  return (
    <div className="fade-in" style={{flex:1}}>
      {/* Header */}
      <div className="page-header">
        <h1>Links</h1>
        <div className="header-actions">
          <div className="period-selector">
            {PERIODS.map(p => <button key={p.v} onClick={() => setDias(p.v)} className={`period-btn ${dias===p.v?'active':''}`}>{p.l}</button>)}
          </div>
          <button className={`btn btn-filter ${showAnalysis ? 'active' : ''}`} onClick={() => setShowAnalysis(s => !s)}>📊 Análise</button>
          <button className="btn btn-filter" onClick={openBulk}><Layers size={14} /> Criar em Lote</button>
          <button className="btn" style={{background:'var(--green)', color:'white', border:'none'}} onClick={openCreate}><Plus size={14} /> Novo Link</button>
        </div>
      </div>

      <div style={{display:'flex'}}>
        {/* Sidebar de grupos */}
        <div onClick={hideCtx} style={{width:200, borderRight:'1px solid var(--border)', padding:'16px 8px', minHeight:'calc(100vh - 80px)', position:'relative'}}>
          <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', padding:'0 8px', marginBottom:8}}>
            <span style={{fontSize:10, fontWeight:600, color:'var(--text-3)', textTransform:'uppercase', letterSpacing:'0.5px'}}>Grupos</span>
            <button onClick={() => ctxCreateFolder(null)} style={{background:'none', border:'none', cursor:'pointer', color:'var(--green)', fontSize:14, fontFamily:'Inter'}} title="Nova pasta">+</button>
          </div>
          <div onClick={() => setGrupo('')} style={{padding:'6px 12px', borderRadius:6, cursor:'pointer', fontSize:12, marginBottom:2, transition:'all 0.15s',
            color: !grupo ? 'var(--green)' : 'var(--text-2)', background: !grupo ? 'rgba(16,185,129,0.1)' : 'transparent'}}
            onMouseEnter={e => { if(grupo) e.currentTarget.style.background='rgba(255,255,255,0.04)'; }}
            onMouseLeave={e => { if(grupo) e.currentTarget.style.background='transparent'; }}>
            Todos
          </div>
          {/* Pastas */}
          {pastas.map(p => {
            const isCollapsed = collapsedFolders[p.id];
            return (
              <React.Fragment key={'p'+p.id}>
                <div onClick={() => setCollapsedFolders(prev => ({...prev, [p.id]: !prev[p.id]}))}
                  onContextMenu={e => showCtx(e, 'folder', p)}
                  style={{padding:'6px 12px', borderRadius:6, fontSize:12, color:'var(--text-3)', fontWeight:600, marginTop:8, display:'flex', alignItems:'center', gap:4, cursor:'pointer', transition:'color 0.15s'}}
                  onMouseEnter={e => e.currentTarget.style.color='var(--text-1)'}
                  onMouseLeave={e => e.currentTarget.style.color='var(--text-3)'}>
                  <span style={{fontSize:10, transition:'transform 0.2s', display:'inline-block', transform: isCollapsed ? 'rotate(-90deg)' : 'rotate(0)'}}>▼</span>
                  📁 {p.nome} <span style={{fontSize:10, color:'var(--text-3)', marginLeft:'auto'}}>{p.total_links}</span>
                </div>
                {!isCollapsed && (p.grupos||[]).map(g => (
                  <div key={g.grupo} onClick={() => setGrupo(g.grupo)}
                    onContextMenu={e => showCtx(e, 'grupo_in_folder', {grupo: g.grupo, folderId: p.id, folderName: p.nome})}
                    style={{padding:'4px 12px 4px 28px', borderRadius:6, cursor:'pointer', fontSize:11, marginBottom:1, transition:'all 0.15s',
                      color: grupo === g.grupo ? 'var(--green)' : 'var(--text-2)', background: grupo === g.grupo ? 'rgba(16,185,129,0.1)' : 'transparent'}}
                    onMouseEnter={e => { if(grupo !== g.grupo) e.currentTarget.style.background='rgba(255,255,255,0.04)'; }}
                    onMouseLeave={e => { if(grupo !== g.grupo) e.currentTarget.style.background='transparent'; }}>
                    • {g.grupo} <span style={{fontSize:10, color:'var(--text-3)', marginLeft:4}}>{g.total}</span>
                  </div>
                ))}
              </React.Fragment>
            );
          })}
          {/* Soltos */}
          {gruposSoltos.length > 0 && <div style={{fontSize:9, color:'var(--text-3)', padding:'8px 12px 2px', textTransform:'uppercase'}}>Sem pasta</div>}
          {gruposSoltos.map(g => (
            <div key={g.grupo} onClick={() => setGrupo(g.grupo)}
              onContextMenu={e => showCtx(e, 'grupo_solto', {grupo: g.grupo})}
              style={{padding:'4px 12px', borderRadius:6, cursor:'pointer', fontSize:11, marginBottom:1, transition:'all 0.15s',
                color: grupo === g.grupo ? 'var(--green)' : 'var(--text-2)', background: grupo === g.grupo ? 'rgba(16,185,129,0.1)' : 'transparent'}}
              onMouseEnter={e => { if(grupo !== g.grupo) e.currentTarget.style.background='rgba(255,255,255,0.04)'; }}
              onMouseLeave={e => { if(grupo !== g.grupo) e.currentTarget.style.background='transparent'; }}>
              • {g.grupo} <span style={{fontSize:10, color:'var(--text-3)', marginLeft:4}}>{g.total}</span>
            </div>
          ))}
        </div>

        {/* Table area */}
        <div style={{flex:1, padding:'16px 24px'}}>
          {showAnalysis && <LinksAnalysis allLinks={links} dias={dias} />}
          {/* Search + sort */}
          <div style={{display:'flex', gap:10, marginBottom:12}}>
            <input value={busca} onChange={e => setBusca(e.target.value)} placeholder="Buscar slug, titulo ou grupo..."
              style={{flex:1, padding:'8px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:8, color:'var(--text-1)', fontSize:12, fontFamily:'Inter'}} />
            <select value={ordenar} onChange={e => setOrdenar(e.target.value)}
              style={{padding:'8px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid var(--border)', borderRadius:8, color:'var(--text-2)', fontSize:12, fontFamily:'Inter'}}>
              <option value="cliques">Mais cliques</option>
              <option value="vendas">Mais vendas</option>
              <option value="receita">Mais receita</option>
              <option value="conversao">Melhor conversao</option>
              <option value="criado_em">Mais recentes</option>
            </select>
          </div>

          {/* Table */}
          <div style={{overflowX:'auto'}}>
            <table style={{width:'100%', borderCollapse:'collapse'}}>
              <thead>
                <tr>
                  {[
                    {l:'Slug',k:null},{l:'Titulo',k:null},{l:'Grupo',k:null},{l:'Data',k:'data_postagem'},
                    {l:'Cliques',k:'cliques'},{l:'PV',k:'pageviews'},{l:'Scroll',k:'scroll_medio'},{l:'CK',k:'checkout_clicks'},
                    {l:'PV→CK',k:null},{l:'Vendas',k:'vendas'},{l:'Receita',k:'receita'},{l:'Conv.',k:'conversao'},{l:'',k:null}
                  ].map((h,i) =>
                    <th key={i} onClick={() => { if(h.k) { if(sortCol===h.k) setSortDir(d=>d==='desc'?'asc':'desc'); else { setSortCol(h.k); setSortDir('desc'); } setOrdenar(h.k); }}}
                      style={{padding:'8px 8px', textAlign:'left', color: sortCol===h.k ? 'var(--green)' : 'var(--text-3)', fontSize:10, textTransform:'uppercase', letterSpacing:'0.5px', borderBottom:'1px solid var(--border)', fontWeight:600, whiteSpace:'nowrap', cursor:h.k?'pointer':'default'}}>
                      {h.l}{sortCol===h.k ? (sortDir==='desc' ? ' ↓' : ' ↑') : ''}
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {links.length === 0 && <tr><td colSpan={13} style={{textAlign:'center', color:'var(--text-3)', padding:40, fontSize:13}}>Nenhum link</td></tr>}
                {links.map(l => {
                  const pvCk = l.pageviews > 0 ? (l.checkout_clicks / l.pageviews * 100).toFixed(1) : '0.0';
                  const isExp = expandedId === l.id;
                  return (
                    <React.Fragment key={l.id}>
                      <tr onClick={() => toggleExpand(l.id)} style={{cursor:'pointer', transition:'background 0.15s', background: isExp ? 'rgba(255,255,255,0.03)' : 'transparent'}}
                        onMouseEnter={e => { if(!isExp) e.currentTarget.style.background='rgba(255,255,255,0.02)'; }}
                        onMouseLeave={e => { if(!isExp) e.currentTarget.style.background='transparent'; }}>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:12}}>
                          <a href={'/'+l.slug} target="_blank" rel="noreferrer" style={{color:'var(--green)', textDecoration:'none', fontWeight:600}} onClick={e => e.stopPropagation()}>/{l.slug}</a>
                          <button onClick={e => {e.stopPropagation(); copySlug(l.slug);}} style={{background:'none', border:'none', cursor:'pointer', marginLeft:4, color: copied===l.slug?'var(--green)':'var(--text-3)', fontSize:10, fontFamily:'Inter'}}>
                            {copied===l.slug ? '✓' : 'copiar'}
                          </button>
                        </td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:11, color:'var(--text-2)'}}>{l.titulo||'-'}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)'}}>
                          {l.grupo ? <span style={{padding:'2px 6px', borderRadius:8, fontSize:10, background:'rgba(255,255,255,0.06)', color:'var(--text-2)'}}>{l.grupo}</span> : '-'}
                        </td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:11, color:'var(--text-3)'}}>{fmtDate(l.data_postagem)}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:12, fontWeight:600}}>{fmtNum(l.cliques)}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:12}}>{fmtNum(l.pageviews)}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:12}}>{Math.round(l.scroll_medio)}%</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:12}}>{fmtNum(l.checkout_clicks)}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:11}}>{parseFloat(pvCk)>0?<span style={{color:'var(--orange)'}}>{pvCk}%</span>:'-'}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:12, fontWeight:600, color:'var(--green)'}}>{fmtNum(l.vendas)}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)', fontSize:12, fontWeight:600, color:'var(--green)'}}>{fmt(l.receita)}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)'}}>{convBadge(l.conversao)}</td>
                        <td style={{padding:'10px 8px', borderBottom:'1px solid var(--border)'}} onClick={e => e.stopPropagation()}>
                          <div style={{display:'flex', gap:3}}>
                            <button onClick={() => openEdit(l.id)} style={{background:'none', border:'1px solid var(--border)', borderRadius:5, padding:'3px 6px', cursor:'pointer', color:'var(--text-3)', fontSize:10, fontFamily:'Inter'}}>Edit</button>
                            <button onClick={() => deleteLink(l.id, l.slug)} style={{background:'none', border:'1px solid rgba(239,68,68,0.2)', borderRadius:5, padding:'3px 6px', cursor:'pointer', color:'var(--red)', fontSize:10, fontFamily:'Inter'}}>X</button>
                          </div>
                        </td>
                      </tr>
                      {isExp && (
                        <tr><td colSpan={13} style={{padding:'16px 20px', background:'rgba(11,15,25,0.6)', borderBottom:'1px solid var(--border)'}}>
                          {!detail ? <div style={{textAlign:'center', color:'var(--text-3)', padding:16}}>Carregando...</div> : (
                            <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fit, minmax(200px, 1fr))', gap:12}}>
                              <div className="glass" style={{padding:12, borderRadius:10}}>
                                <div style={{fontSize:10, color:'var(--text-3)', textTransform:'uppercase', marginBottom:6}}>Paises</div>
                                {(detail.paises||[]).map((p,i) => <div key={i} style={{display:'flex', justifyContent:'space-between', padding:'2px 0', fontSize:11}}><span style={{color:'var(--text-2)'}}>{p.pais}</span><span style={{fontWeight:600}}>{p.total}</span></div>)}
                                {!(detail.paises||[]).length && <div style={{color:'var(--text-3)', fontSize:11}}>-</div>}
                              </div>
                              <div className="glass" style={{padding:12, borderRadius:10}}>
                                <div style={{fontSize:10, color:'var(--text-3)', textTransform:'uppercase', marginBottom:6}}>Dispositivos</div>
                                {(detail.dispositivos||[]).map((d,i) => <div key={i} style={{display:'flex', justifyContent:'space-between', padding:'2px 0', fontSize:11}}><span style={{color:'var(--text-2)'}}>{d.dispositivo}</span><span style={{fontWeight:600}}>{d.total}</span></div>)}
                              </div>
                              {detail.scroll_25 !== undefined && (
                                <div className="glass" style={{padding:12, borderRadius:10}}>
                                  <div style={{fontSize:10, color:'var(--text-3)', textTransform:'uppercase', marginBottom:6}}>Landing Page - Tempo: {Math.round(detail.tempo_medio||0)}s</div>
                                  <div style={{display:'flex', gap:4}}>
                                    {[25,50,75,100].map(t => <div key={t} style={{flex:1, textAlign:'center', padding:'4px', background:'rgba(255,255,255,0.04)', borderRadius:4}}><div style={{fontSize:14, fontWeight:700, color:'var(--green)'}}>{detail['scroll_'+t]||0}</div><div style={{fontSize:8, color:'var(--text-3)'}}>&gt;{t}%</div></div>)}
                                  </div>
                                </div>
                              )}
                              {detail.vendas?.total > 0 && (
                                <div className="glass" style={{padding:12, borderRadius:10, borderColor:'rgba(16,185,129,0.2)'}}>
                                  <div style={{fontSize:10, color:'var(--green)', textTransform:'uppercase', marginBottom:6}}>Vendas ({detail.vendas.total})</div>
                                  {(detail.vendas.produtos||[]).map((p,i) => <div key={i} style={{display:'flex', justifyContent:'space-between', padding:'2px 0', fontSize:11}}><span style={{color:'var(--text-2)', maxWidth:130, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>{p.produto}</span><span style={{color:'var(--green)', fontWeight:600}}>{p.total}x {fmt(p.receita)}</span></div>)}
                                </div>
                              )}
                            </div>
                          )}
                        </td></tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Create/Edit Modal */}
      {showModal && createPortal(
        <div style={modalOverlayStyle} onClick={() => setShowModal(false)}>
          <div style={{...modalBoxStyle, width:500, padding:32}} onClick={e => e.stopPropagation()}>
            <div style={{display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:20}}><h2 style={{fontSize:16, fontWeight:600}}>{editId ? 'Editar Link' : 'Novo Link'}</h2><button onClick={() => setShowModal(false)} style={{cursor:'pointer', color:'#8b949e', background:'none', border:'none'}}>✕</button></div>
            {[{l:'Slug',k:'slug',p:'meu-link'},{l:'URL Destino',k:'url_destino',p:'https://exemplo.com'},{l:'Titulo',k:'titulo',p:'Opcional'},{l:'Grupo',k:'grupo',p:'Opcional'}].map(f =>
              <div key={f.k} style={{marginBottom:10}}><label style={{fontSize:10, color:'#8b949e', display:'block', marginBottom:3}}>{f.l}</label>
                <input value={form[f.k]} onChange={e => setForm({...form,[f.k]:e.target.value})} placeholder={f.p} style={{width:'100%', padding:'8px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:8, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} /></div>
            )}
            <div style={{marginBottom:10}}><label style={{fontSize:10, color:'#8b949e', display:'block', marginBottom:3}}>Data Postagem</label>
              <input type="date" value={form.data_postagem} onChange={e => setForm({...form, data_postagem:e.target.value})} style={{width:'100%', padding:'8px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:8, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} /></div>
            <div style={{display:'flex', justifyContent:'flex-end', gap:8, marginTop:14}}>
              <button className="btn btn-filter" onClick={() => setShowModal(false)}>Cancelar</button>
              <button className="btn" style={{background:'#10b981', color:'white', border:'none'}} onClick={saveLink}>Salvar</button>
            </div>
          </div>
        </div>,
        document.body
      )}

      {/* Context Menu */}
      {ctxMenu && (
        <div onClick={hideCtx} style={{position:'fixed', inset:0, zIndex:200}}>
          <div onClick={e => e.stopPropagation()} className="glass fade-in" style={{
            position:'fixed', left:ctxMenu.x, top:ctxMenu.y, padding:'6px 0', minWidth:200, zIndex:201, borderRadius:10,
            boxShadow:'0 8px 24px rgba(0,0,0,0.5)'
          }}>
            {/* Folder context menu */}
            {ctxMenu.type === 'folder' && (<>
              <div onClick={() => ctxCreateFolder(ctxMenu.data.id)} style={ctxItemStyle}>
                <FolderPlus size={14} /> Criar subpasta
              </div>
              <div onClick={() => ctxRenameFolder(ctxMenu.data.id, ctxMenu.data.nome)} style={ctxItemStyle}>
                <Edit2 size={14} /> Renomear
              </div>
              <div style={{height:1, background:'var(--border)', margin:'4px 0'}} />
              <div style={{padding:'4px 14px', fontSize:9, color:'var(--text-3)', textTransform:'uppercase'}}>Mover grupo para cá</div>
              <div style={{maxHeight:150, overflowY:'auto'}}>
                {[...gruposSoltos, ...(pastas.flatMap(p => (p.grupos||[]).filter(g => true)))].map(g => (
                  <div key={g.grupo} onClick={() => ctxMoveGrupoToFolder(ctxMenu.data.id, g.grupo)} style={{...ctxSubStyle}}>
                    • {g.grupo} <span style={{color:'var(--text-3)', marginLeft:'auto', fontSize:10}}>{g.total}</span>
                  </div>
                ))}
              </div>
              <div style={{height:1, background:'var(--border)', margin:'4px 0'}} />
              <div onClick={() => ctxDeleteFolder(ctxMenu.data.id, ctxMenu.data.nome)} style={{...ctxItemStyle, color:'var(--red)'}}>
                <Trash2 size={14} /> Deletar pasta
              </div>
            </>)}

            {/* Grupo in folder context menu */}
            {ctxMenu.type === 'grupo_in_folder' && (<>
              <div style={{padding:'4px 14px', fontSize:9, color:'var(--text-3)', textTransform:'uppercase'}}>Mover "{ctxMenu.data.grupo}" para</div>
              {pastas.filter(p => p.id !== ctxMenu.data.folderId).map(p => (
                <div key={p.id} onClick={() => ctxMoveGrupoToFolder(p.id, ctxMenu.data.grupo)} style={ctxSubStyle}>
                  📁 {p.nome}
                </div>
              ))}
              <div style={{height:1, background:'var(--border)', margin:'4px 0'}} />
              <div onClick={() => ctxRemoveFromFolder(ctxMenu.data.grupo)} style={ctxItemStyle}>
                <X size={14} /> Remover da pasta
              </div>
            </>)}

            {/* Grupo solto context menu */}
            {ctxMenu.type === 'grupo_solto' && (<>
              <div style={{padding:'4px 14px', fontSize:9, color:'var(--text-3)', textTransform:'uppercase'}}>Mover "{ctxMenu.data.grupo}" para</div>
              {pastas.map(p => (
                <div key={p.id} onClick={() => ctxMoveGrupoToFolder(p.id, ctxMenu.data.grupo)} style={ctxSubStyle}>
                  📁 {p.nome}
                </div>
              ))}
              {pastas.length === 0 && <div style={{padding:'6px 14px', fontSize:11, color:'var(--text-3)'}}>Crie uma pasta primeiro</div>}
            </>)}
          </div>
        </div>
      )}

      {/* Bulk Create Modal */}
      {showBulk && createPortal(
        <div style={modalOverlayStyle} onClick={() => setShowBulk(false)}>
          <div style={{...modalBoxStyle, padding:28, width:1100, maxWidth:'96%', maxHeight:'90vh', overflowY:'auto'}} onClick={e => e.stopPropagation()}>
            {/* Header */}
            <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:16}}>
              <h2 style={{fontSize:16, fontWeight:600, color:'#e6edf3'}}>Criar Links</h2>
              <div style={{display:'flex', gap:6, alignItems:'center'}}>
                <select value={selectedTemplate} onChange={e => setSelectedTemplate(e.target.value)} style={{padding:'6px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#c9d1d9', fontSize:11, fontFamily:'Inter', minWidth:140}}>
                  <option value="">Template...</option>
                  {templateNames.map(n => <option key={n} value={n}>{n}</option>)}
                </select>
                <button className="btn btn-filter" style={{fontSize:10, padding:'5px 10px'}} onClick={loadTemplate}>Carregar</button>
                <button className="btn btn-filter" style={{fontSize:10, padding:'5px 10px'}} onClick={saveTemplate}>Salvar</button>
                {selectedTemplate && <button className="btn" style={{fontSize:10, padding:'5px 10px', color:'#ef4444', border:'1px solid rgba(239,68,68,0.2)', background:'rgba(239,68,68,0.05)'}} onClick={deleteTemplate}>Deletar</button>}
                <div style={{width:1, height:20, background:'rgba(255,255,255,0.08)', margin:'0 4px'}} />
                <button onClick={() => setShowBulk(false)} style={{cursor:'pointer', color:'#8b949e', background:'none', border:'none', fontSize:16}}>✕</button>
              </div>
            </div>

            {/* Global fields */}
            <div style={{display:'flex', gap:10, marginBottom:14}}>
              <div style={{flex:1}}><label style={{fontSize:10, color:'#8b949e', display:'block', marginBottom:3}}>Grupo (todos)</label>
                <input value={bulkGrupo} onChange={e => setBulkGrupo(e.target.value)} placeholder="ex: 02-04" style={{width:'100%', padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} /></div>
              <div style={{flex:0.8}}><label style={{fontSize:10, color:'#8b949e', display:'block', marginBottom:3}}>Data Postagem</label>
                <input type="date" value={bulkData} onChange={e => setBulkData(e.target.value)} style={{width:'100%', padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} /></div>
              <div style={{flex:1}}><label style={{fontSize:10, color:'#8b949e', display:'block', marginBottom:3}}>Sufixo do Slug</label>
                <input value={bulkSufixo} onChange={e => setBulkSufixo(e.target.value)} placeholder="ex: 0402" style={{width:'100%', padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} /></div>
              <div style={{flex:1}}><label style={{fontSize:10, color:'#8b949e', display:'block', marginBottom:3}}>Aplicar UTM Source</label>
                <div style={{display:'flex', gap:4}}>
                  <input value={bulkSourceAll} onChange={e => setBulkSourceAll(e.target.value)} placeholder="ex: 0402" style={{flex:1, padding:'8px 10px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} />
                  <button className="btn" style={{background:'#10b981', color:'white', border:'none', padding:'6px 12px', fontSize:10}} onClick={applySourceAll}>Aplicar</button>
                </div>
              </div>
            </div>

            {/* Column headers */}
            <div style={{display:'flex', gap:8, padding:'6px 0', borderBottom:'1px solid rgba(255,255,255,0.08)', marginBottom:4}}>
              <div style={{flex:2, fontSize:10, color:'#8b949e', fontWeight:600, textTransform:'uppercase'}}>Slug Base</div>
              <div style={{flex:1.2, fontSize:10, color:'#8b949e', fontWeight:600, textTransform:'uppercase'}}>Slug Final</div>
              <div style={{flex:1.5, fontSize:10, color:'#8b949e', fontWeight:600, textTransform:'uppercase'}}>Titulo</div>
              <div style={{flex:3, fontSize:10, color:'#8b949e', fontWeight:600, textTransform:'uppercase'}}>URL Destino</div>
              <div style={{flex:1, fontSize:10, color:'#8b949e', fontWeight:600, textTransform:'uppercase'}}>UTM Source</div>
              <div style={{width:28}} />
            </div>

            {/* Rows */}
            <div style={{maxHeight:350, overflowY:'auto'}}>
              {bulkRows.map((r, i) => (
                <div key={i} style={{display:'flex', gap:8, marginBottom:4, alignItems:'center'}}>
                  <input value={r.slug} onChange={e => updateBulkRow(i,'slug',e.target.value)} placeholder="slug-base" style={{flex:2, padding:'7px 8px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} />
                  <div style={{flex:1.2, fontSize:11, color:'#10b981', padding:'7px 4px', overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>{r.slug ? r.slug + (bulkSufixo ? '-'+bulkSufixo : '') : '-'}</div>
                  <input value={r.titulo} onChange={e => updateBulkRow(i,'titulo',e.target.value)} placeholder="titulo" style={{flex:1.5, padding:'7px 8px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} />
                  <input value={r.url} onChange={e => updateBulkRow(i,'url',e.target.value)} placeholder="https://destino.com" style={{flex:3, padding:'7px 8px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} />
                  <input value={r.source} onChange={e => updateBulkRow(i,'source',e.target.value)} placeholder="0402" style={{flex:1, padding:'7px 8px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:6, color:'#e6edf3', fontSize:12, fontFamily:'Inter'}} />
                  <button onClick={() => removeBulkRow(i)} style={{width:28, background:'none', border:'none', cursor:'pointer', color:'#ef4444', fontSize:12}}>✕</button>
                </div>
              ))}
            </div>

            <button className="btn btn-filter" onClick={addBulkRow} style={{marginTop:8, fontSize:10}}>+ Adicionar linha</button>

            <div style={{marginTop:12, padding:'8px 12px', background:'rgba(16,185,129,0.06)', border:'1px solid rgba(16,185,129,0.15)', borderRadius:8, fontSize:11, color:'#8b949e'}}>
              <strong style={{color:'#10b981'}}>Slug final</strong> = slug base + sufixo | <strong style={{color:'#10b981'}}>utm_campaign</strong> = slug final (automatico)
            </div>

            <div style={{display:'flex', justifyContent:'flex-end', gap:8, marginTop:16}}>
              <button className="btn btn-filter" onClick={() => setShowBulk(false)}>Cancelar</button>
              <button className="btn" style={{background:'#10b981', color:'white', border:'none'}} onClick={saveBulk}>Criar Links</button>
            </div>
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
