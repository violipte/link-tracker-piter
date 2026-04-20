import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// Limpar hash params do tracker v1
if (window.location.hash && window.location.hash.includes('page=')) {
  window.history.replaceState(null, '', window.location.pathname);
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
