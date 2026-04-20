import { useState } from 'react';
import Sidebar from './components/Sidebar';
import Vendas from './pages/Vendas';
import Links from './pages/Links';
import YouTubePage from './pages/YouTube';
import Transactions from './pages/Transactions';

function App() {
  const [page, setPage] = useState('vendas');
  const [showTracker, setShowTracker] = useState(false);

  return (
    <div className="app-layout">
      <Sidebar activePage={page} onNavigate={setPage} onShowTracker={() => setShowTracker(true)} />
      <div className="main-content">
        {page === 'vendas' && <Vendas />}
        {page === 'transactions' && <Transactions />}
        {page === 'links' && <Links />}
        {page === 'youtube' && <YouTubePage />}
      </div>

      {/* Tracker Snippet Modal */}
      {showTracker && (
        <div className="modal-overlay" onClick={() => setShowTracker(false)}>
          <div className="glass fade-in" style={{padding:32, width:650, maxWidth:'90%'}} onClick={e => e.stopPropagation()}>
            <div style={{display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:16}}>
              <h2 style={{fontSize:16, fontWeight:600}}>Código do Tracker (Landing Pages)</h2>
              <button style={{background:'none', border:'none', cursor:'pointer', color:'var(--text-3)', fontSize:18}} onClick={() => setShowTracker(false)}>✕</button>
            </div>
            <p style={{fontSize:12, color:'var(--text-2)', marginBottom:16}}>
              Insira este código antes do <code style={{background:'rgba(255,255,255,0.1)', padding:'2px 6px', borderRadius:4, fontSize:11}}>&lt;/body&gt;</code> em todas as suas landing pages para rastrear scroll, tempo e checkout clicks.
            </p>
            <div style={{position:'relative'}}>
              <pre style={{background:'rgba(11,15,25,0.8)', border:'1px solid rgba(16,185,129,0.2)', borderRadius:10, padding:16, fontSize:13, color:'var(--green)', overflowX:'auto', whiteSpace:'pre-wrap', lineHeight:1.6}}>
{`<script src="https://your-domain.com/static/tracker.js" data-checkout="a[href*='hotmart']"></script>`}
              </pre>
              <button onClick={() => {
                navigator.clipboard.writeText(`<script src="https://your-domain.com/static/tracker.js" data-checkout="a[href*='hotmart']"></script>`);
                alert('Código copiado!');
              }} className="btn" style={{position:'absolute', top:10, right:10, background:'var(--green)', color:'white', border:'none', padding:'5px 12px', fontSize:11}}>
                Copiar
              </button>
            </div>
            <div style={{marginTop:16, padding:'12px 16px', background:'rgba(255,255,255,0.03)', border:'1px solid var(--border)', borderRadius:10, fontSize:12, color:'var(--text-2)', lineHeight:1.8}}>
              <strong style={{color:'var(--text-1)'}}>Como funciona:</strong><br/>
              • O <strong style={{color:'var(--green)'}}>utm_campaign</strong> (slug) é passado automaticamente pelo redirect do link<br/>
              • O tracker registra: pageview, scroll %, tempo na página e clique no checkout<br/>
              • Ao clicar no checkout, adiciona <strong style={{color:'var(--green)'}}>src=slug</strong> na URL da Hotmart<br/>
              • Ajuste o <strong style={{color:'var(--green)'}}>data-checkout</strong> para o seletor do botão de compra da sua LP
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
