import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { api } from '../api';
import { Plus, Trash2, ExternalLink, X, Pencil } from 'lucide-react';

const modalOverlayStyle = {position:'fixed',top:0,left:0,right:0,bottom:0,background:'rgba(0,0,0,0.7)',display:'flex',alignItems:'center',justifyContent:'center',zIndex:9999};
const modalBoxStyle = {background:'#121826',border:'1px solid rgba(255,255,255,0.08)',borderRadius:16,position:'relative',zIndex:10000};

const fmt = (v) => 'US$ ' + (v || 0).toFixed(2);
const fmtDate = (d) => {
  if (!d) return '-';
  if (/^\d{4}-\d{2}-\d{2}$/.test(d)) { const [y,m,day] = d.split('-'); return `${day}/${m}/${y}`; }
  return d;
};
const convBadge = (v) => {
  const color = v >= 2 ? 'var(--green)' : v >= 1 ? 'var(--orange)' : 'var(--red)';
  const bg = v >= 2 ? 'rgba(16,185,129,0.15)' : v >= 1 ? 'rgba(245,158,11,0.15)' : 'rgba(239,68,68,0.15)';
  return <span style={{padding:'2px 8px', borderRadius:10, fontSize:11, fontWeight:600, color, background:bg}}>{v}%</span>;
};

export default function YouTubePage() {
  const [canais, setCanais] = useState([]);
  const [activeChannel, setActiveChannel] = useState(null);
  const [videos, setVideos] = useState([]);
  const [linksData, setLinksData] = useState([]);
  const [dias, setDias] = useState(30);
  const [showAdd, setShowAdd] = useState(false);
  const [channelInput, setChannelInput] = useState('');
  const [tagInput, setTagInput] = useState('');
  const [slugInput, setSlugInput] = useState('');
  const [editChannel, setEditChannel] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => { api.getCanais().then(c => setCanais(c || [])); }, []);

  const loadVideos = async (canal) => {
    setActiveChannel(canal);
    setLoading(true);
    const [vids, links] = await Promise.all([
      api.getVideos(canal.channel_id, dias),
      api.getLinksEnriched({dias, ordenar:'cliques', ordem:'desc'})
    ]);
    setVideos(vids || []);
    setLinksData(links || []);
    setLoading(false);
  };

  useEffect(() => { if (activeChannel) loadVideos(activeChannel); }, [dias]);

  const addCanal = async () => {
    if (!channelInput) return;
    const r = await api.addCanal({channel_id: channelInput, tag: tagInput, slug_pagina: slugInput});
    if (r?.ok) {
      setCanais(await api.getCanais());
      setShowAdd(false);
      setChannelInput('');
      setTagInput('');
      setSlugInput('');
    } else {
      alert(r?.erro || 'Erro');
    }
  };

  const saveEdit = async () => {
    if (!editChannel) return;
    await api.updateCanal(editChannel.channel_id, {tag: tagInput, slug_pagina: slugInput});
    const updated = await api.getCanais();
    setCanais(updated);
    if (activeChannel?.channel_id === editChannel.channel_id) {
      setActiveChannel(updated.find(c => c.channel_id === editChannel.channel_id));
    }
    setEditChannel(null);
    setTagInput('');
    setSlugInput('');
  };

  const openEdit = (e, canal) => {
    e.stopPropagation();
    setEditChannel(canal);
    setTagInput(canal.tag || '');
    setSlugInput(canal.slug_pagina || '');
  };

  const removeCanal = async (id, nome) => {
    if (!confirm(`Remover canal "${nome}"?`)) return;
    await api.removeCanal(id);
    setCanais(await api.getCanais());
    if (activeChannel?.channel_id === id) { setActiveChannel(null); setVideos([]); }
  };

  // Match video to link - filtra por slug_pagina do canal para evitar cruzamento entre canais
  const matchLink = (video) => {
    if (!activeChannel) return null;
    const slugPagina = (activeChannel.slug_pagina || '').toLowerCase();
    const tags = activeChannel.tag ? activeChannel.tag.split('/').map(t => t.trim().toUpperCase()) : [];
    const pubDate = video.publicado_em;

    // Filtra links que pertencem a este canal pelo slug da página
    const linksDoCanal = slugPagina
      ? linksData.filter(l => l.slug && l.slug.toLowerCase().includes(slugPagina))
      : linksData;

    const videosPorData = {};
    videos.forEach(v => { if (!videosPorData[v.publicado_em]) videosPorData[v.publicado_em] = []; videosPorData[v.publicado_em].push(v); });
    const videosNoDia = videosPorData[pubDate] || [];
    const posicao = videosNoDia.indexOf(video);
    const tagDoVideo = tags[posicao] || tags[0] || '';

    if (tagDoVideo) {
      const match = linksDoCanal.find(l => {
        if (!l.data_postagem || l.data_postagem !== pubDate) return false;
        if (!l.titulo) return false;
        const t = l.titulo.toUpperCase();
        return t === tagDoVideo || tagDoVideo.startsWith(t) || t.startsWith(tagDoVideo);
      });
      if (match) return match;
    }
    return linksDoCanal.find(l => l.data_postagem === pubDate && !l.titulo) || null;
  };

  const PERIODS = [{v:7,l:'7d'},{v:30,l:'30d'},{v:90,l:'90d'}];

  return (
    <div className="fade-in" style={{flex:1}}>
      <div className="page-header">
        <h1>YouTube</h1>
        <div className="header-actions">
          <button className="btn" style={{background:'var(--green)', color:'white', border:'none'}} onClick={() => setShowAdd(true)}>
            <Plus size={14} /> Adicionar Canal
          </button>
        </div>
      </div>

      <div style={{padding:32}}>
        {/* Channel cards */}
        <div style={{display:'grid', gridTemplateColumns:'repeat(auto-fill, minmax(280px, 1fr))', gap:12, marginBottom:24}}>
          {canais.map(c => (
            <div key={c.channel_id} className="glass" onClick={() => loadVideos(c)}
              style={{padding:'16px 20px', cursor:'pointer', display:'flex', gap:12, alignItems:'center', position:'relative', transition:'all 0.2s',
                borderColor: activeChannel?.channel_id === c.channel_id ? 'rgba(16,185,129,0.4)' : undefined}}
              onMouseEnter={e => e.currentTarget.style.transform='translateY(-2px)'}
              onMouseLeave={e => e.currentTarget.style.transform='none'}>
              {c.thumb && <img src={c.thumb} alt="" style={{width:40, height:40, borderRadius:'50%'}} onError={e => e.target.style.display='none'} />}
              <div style={{flex:1, overflow:'hidden'}}>
                <div style={{fontWeight:600, fontSize:14, whiteSpace:'nowrap', overflow:'hidden', textOverflow:'ellipsis'}}>{c.nome}</div>
                <div style={{fontSize:11, color:'var(--text-3)', display:'flex', gap:6, alignItems:'center', flexWrap:'wrap'}}>
                  {c.tag && <span style={{padding:'1px 6px', borderRadius:8, background:'rgba(16,185,129,0.15)', color:'var(--green)', fontSize:10, fontWeight:600}}>{c.tag}</span>}
                  {c.slug_pagina && <span style={{padding:'1px 6px', borderRadius:8, background:'rgba(59,130,246,0.15)', color:'var(--blue, #3b82f6)', fontSize:10, fontWeight:600}}>/{c.slug_pagina}</span>}
                  {(c.inscritos||0).toLocaleString()} inscritos | {c.total_videos} videos
                </div>
              </div>
              <div style={{position:'absolute', top:8, right:8, display:'flex', gap:4}}>
                <button onClick={e => openEdit(e, c)}
                  style={{background:'none', border:'none', cursor:'pointer', color:'var(--text-3)', opacity:0.5, fontSize:12}}
                  onMouseEnter={e => e.currentTarget.style.opacity=1}
                  onMouseLeave={e => e.currentTarget.style.opacity=0.5}>
                  <Pencil size={13} />
                </button>
                <button onClick={e => { e.stopPropagation(); removeCanal(c.channel_id, c.nome); }}
                  style={{background:'none', border:'none', cursor:'pointer', color:'var(--red)', opacity:0.5, fontSize:12}}
                  onMouseEnter={e => e.currentTarget.style.opacity=1}
                  onMouseLeave={e => e.currentTarget.style.opacity=0.5}>
                  <X size={14} />
                </button>
              </div>
            </div>
          ))}
          {canais.length === 0 && (
            <div style={{gridColumn:'1/-1', textAlign:'center', padding:48, color:'var(--text-3)', fontSize:14}}>
              Nenhum canal cadastrado. Clique em "+ Adicionar Canal".
            </div>
          )}
        </div>

        {/* Videos table */}
        {activeChannel && (
          <div className="glass" style={{padding:24}}>
            <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:16}}>
              <div style={{fontSize:16, fontWeight:600}}>Videos - {activeChannel.nome}</div>
              <div className="period-selector">
                {PERIODS.map(p => (
                  <button key={p.v} onClick={() => setDias(p.v)} className={`period-btn ${dias === p.v ? 'active' : ''}`}>{p.l}</button>
                ))}
              </div>
            </div>

            {loading ? (
              <div style={{textAlign:'center', padding:32, color:'var(--text-3)'}}>Carregando videos...</div>
            ) : (
              <div style={{overflowX:'auto'}}>
                <table style={{width:'100%', borderCollapse:'collapse'}}>
                  <thead>
                    <tr>
                      {['Video','Publicado','Views','Likes','Link Tracker','Cliques','Views→CL','Checkout','PV→CK','Vendas','Receita','Conv.'].map((h,i) => (
                        <th key={i} style={{padding:'10px 10px', textAlign:'left', color:'var(--text-3)', fontSize:10, textTransform:'uppercase', letterSpacing:'0.5px', borderBottom:'1px solid var(--border)', fontWeight:600, whiteSpace:'nowrap'}}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {videos.length === 0 && (
                      <tr><td colSpan={12} style={{textAlign:'center', color:'var(--text-3)', padding:32, fontSize:13}}>Nenhum video encontrado</td></tr>
                    )}
                    {videos.map((v, i) => {
                      const ml = matchLink(v);
                      const cliques = ml?.cliques || 0;
                      const pv = ml?.pageviews || 0;
                      const checkout = ml?.checkout_clicks || 0;
                      const vendas = ml?.vendas || 0;
                      const receita = ml?.receita || 0;
                      const viewsCl = v.views > 0 && cliques > 0 ? (cliques / v.views * 100).toFixed(2) : '-';
                      const pvCk = pv > 0 && checkout > 0 ? (checkout / pv * 100).toFixed(1) : '-';
                      const conv = cliques > 0 && vendas > 0 ? (vendas / cliques * 100).toFixed(2) : '-';

                      return (
                        <tr key={i} style={{transition:'background 0.15s'}}
                          onMouseEnter={e => e.currentTarget.style.background='rgba(255,255,255,0.02)'}
                          onMouseLeave={e => e.currentTarget.style.background='transparent'}>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', maxWidth:260, overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap'}}>
                            <a href={`https://youtube.com/watch?v=${v.video_id}`} target="_blank" rel="noreferrer" style={{color:'var(--green)', textDecoration:'none', fontSize:12}}>{v.titulo?.substring(0,55)}</a>
                          </td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:12, color:'var(--text-3)'}}>{fmtDate(v.publicado_em)}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:13, fontWeight:600}}>{v.views?.toLocaleString()}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:12}}>{v.likes?.toLocaleString()}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)'}}>
                            {ml ? <span style={{padding:'2px 6px', borderRadius:8, fontSize:10, background:'rgba(16,185,129,0.15)', color:'var(--green)'}}>/{ml.slug}</span> : <span style={{color:'var(--text-3)', fontSize:11}}>-</span>}
                          </td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:13}}>{cliques || '-'}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:12}}>{viewsCl !== '-' ? <span style={{color:'var(--orange)'}}>{viewsCl}%</span> : '-'}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:13}}>{checkout || '-'}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:12}}>{pvCk !== '-' ? <span style={{color:'var(--orange)'}}>{pvCk}%</span> : '-'}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:13, fontWeight:600, color:'var(--green)'}}>{vendas || '-'}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)', fontSize:13, fontWeight:600, color:'var(--green)'}}>{receita > 0 ? fmt(receita) : '-'}</td>
                          <td style={{padding:'10px', borderBottom:'1px solid var(--border)'}}>{conv !== '-' ? convBadge(parseFloat(conv)) : '-'}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Add Channel Modal */}
      {showAdd && createPortal(
        <div style={modalOverlayStyle} onClick={() => setShowAdd(false)}>
          <div style={{...modalBoxStyle, width:440, padding:32}} onClick={e => e.stopPropagation()}>
            <div style={{display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:20}}>
              <h2 style={{fontSize:16, fontWeight:600, color:'#e6edf3'}}>Adicionar Canal YouTube</h2>
              <button onClick={() => setShowAdd(false)} style={{cursor:'pointer', color:'#8b949e', background:'none', border:'none'}}>✕</button>
            </div>
            <div style={{marginBottom:12}}>
              <label style={{fontSize:11, color:'#8b949e', display:'block', marginBottom:4}}>ID ou URL do Canal</label>
              <input value={channelInput} onChange={e => setChannelInput(e.target.value)} placeholder="UCxxxxxxx ou https://youtube.com/channel/UCxxxxxxx"
                style={{width:'100%', padding:'10px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:8, color:'#e6edf3', fontSize:13, fontFamily:'Inter'}} />
            </div>
            <div style={{marginBottom:12}}>
              <label style={{fontSize:11, color:'#8b949e', display:'block', marginBottom:4}}>Tag de identificacao</label>
              <input value={tagInput} onChange={e => setTagInput(e.target.value)} placeholder="ex: DE, EN, CO1 / CO2"
                style={{width:'100%', padding:'10px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:8, color:'#e6edf3', fontSize:13, fontFamily:'Inter'}} />
            </div>
            <div style={{marginBottom:16}}>
              <label style={{fontSize:11, color:'#8b949e', display:'block', marginBottom:4}}>Slug da pagina (para matching)</label>
              <input value={slugInput} onChange={e => setSlugInput(e.target.value)} placeholder="ex: whispers-from-kaelon, divine-love-frequency"
                style={{width:'100%', padding:'10px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:8, color:'#e6edf3', fontSize:13, fontFamily:'Inter'}} />
              <div style={{fontSize:10, color:'#8b949e', marginTop:4}}>Parte fixa do slug dos links deste canal (ex: "the-divine-love-frequency-code" ou "whispers-from-arcturus")</div>
            </div>
            <div style={{display:'flex', justifyContent:'flex-end', gap:8}}>
              <button className="btn btn-filter" onClick={() => setShowAdd(false)}>Cancelar</button>
              <button className="btn" style={{background:'#10b981', color:'white', border:'none'}} onClick={addCanal}>Adicionar</button>
            </div>
          </div>
        </div>,
        document.body)
      }

      {/* Edit Channel Modal */}
      {editChannel && createPortal(
        <div style={modalOverlayStyle} onClick={() => setEditChannel(null)}>
          <div style={{...modalBoxStyle, width:440, padding:32}} onClick={e => e.stopPropagation()}>
            <div style={{display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:20}}>
              <h2 style={{fontSize:16, fontWeight:600, color:'#e6edf3'}}>Editar Canal - {editChannel.nome}</h2>
              <button onClick={() => setEditChannel(null)} style={{cursor:'pointer', color:'#8b949e', background:'none', border:'none'}}>✕</button>
            </div>
            <div style={{marginBottom:12}}>
              <label style={{fontSize:11, color:'#8b949e', display:'block', marginBottom:4}}>Tag de identificacao</label>
              <input value={tagInput} onChange={e => setTagInput(e.target.value)} placeholder="ex: DE, EN, CO1 / CO2"
                style={{width:'100%', padding:'10px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:8, color:'#e6edf3', fontSize:13, fontFamily:'Inter'}} />
            </div>
            <div style={{marginBottom:16}}>
              <label style={{fontSize:11, color:'#8b949e', display:'block', marginBottom:4}}>Slug da pagina (para matching)</label>
              <input value={slugInput} onChange={e => setSlugInput(e.target.value)} placeholder="ex: whispers-from-kaelon, divine-love-frequency"
                style={{width:'100%', padding:'10px 12px', background:'rgba(255,255,255,0.05)', border:'1px solid rgba(255,255,255,0.08)', borderRadius:8, color:'#e6edf3', fontSize:13, fontFamily:'Inter'}} />
              <div style={{fontSize:10, color:'#8b949e', marginTop:4}}>Parte fixa do slug dos links deste canal (ex: "the-divine-love-frequency-code" ou "whispers-from-arcturus")</div>
            </div>
            <div style={{display:'flex', justifyContent:'flex-end', gap:8}}>
              <button className="btn btn-filter" onClick={() => setEditChannel(null)}>Cancelar</button>
              <button className="btn" style={{background:'#10b981', color:'white', border:'none'}} onClick={saveEdit}>Salvar</button>
            </div>
          </div>
        </div>,
        document.body)
      }
    </div>
  );
}
