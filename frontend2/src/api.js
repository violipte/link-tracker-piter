const BASE = '';

async function fetchJson(url, options = {}) {
  const resp = await fetch(BASE + url, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
    credentials: 'include',
  });
  if (resp.status === 401) {
    if (!window.location.pathname.includes('/login')) {
      window.location.href = '/login';
    }
    return null;
  }
  return resp.json();
}

export const api = {
  // Funil / Dashboard
  getFunil: (dias = 30, grupo = '') =>
    fetchJson(`/api/funil?dias=${dias}${grupo ? '&grupo=' + grupo : ''}`),
  getGrupos: () => fetchJson('/api/grupos'),

  // Vendas Dashboard
  getVendasDashboard: (params = {}) => {
    const q = new URLSearchParams();
    if (params.dias) q.set('dias', params.dias);
    if (params.produtos) q.set('produtos', params.produtos);
    if (params.status) q.set('status', params.status);
    if (params.data_inicio) q.set('data_inicio', params.data_inicio);
    if (params.data_fim) q.set('data_fim', params.data_fim);
    return fetchJson('/api/vendas/dashboard?' + q.toString());
  },
  getVendas: () => fetchJson('/api/vendas'),
  importCSV: (formData) =>
    fetch('/api/vendas/import-csv', { method: 'POST', body: formData, credentials: 'include' }).then(r => r.json()),

  // Product Groups
  getProductGroups: () => fetchJson('/api/product-groups'),
  createProductGroup: (data) => fetchJson('/api/product-groups', { method: 'POST', body: JSON.stringify(data) }),
  updateProductGroup: (id, data) => fetchJson(`/api/product-groups/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteProductGroup: (id) => fetchJson(`/api/product-groups/${id}`, { method: 'DELETE' }),
  getVendasByGroup: (id, params = {}) => {
    const q = new URLSearchParams();
    if (params.dias) q.set('dias', params.dias);
    if (params.data_inicio) q.set('data_inicio', params.data_inicio);
    if (params.data_fim) q.set('data_fim', params.data_fim);
    return fetchJson(`/api/vendas/by-group/${id}?${q.toString()}`);
  },

  // Links
  getLinksEnriched: (params) => fetchJson('/api/links/enriched?' + new URLSearchParams(params)),
  getLinks: () => fetchJson('/api/links'),
  getLinkDetail: (id, dias = 30) => fetchJson(`/api/links/${id}/detail?dias=${dias}`),
  createLink: (data) => fetchJson('/api/links', { method: 'POST', body: JSON.stringify(data) }),
  updateLink: (id, data) => fetchJson(`/api/links/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteLink: (id) => fetchJson(`/api/links/${id}`, { method: 'DELETE' }),
  bulkCreate: (data) => fetchJson('/api/links/bulk', { method: 'POST', body: JSON.stringify(data) }),

  // Pastas
  getPastas: () => fetchJson('/api/pastas'),
  createPasta: (data) => fetchJson('/api/pastas', { method: 'POST', body: JSON.stringify(data) }),
  renamePasta: (id, nome) => fetchJson(`/api/pastas/${id}`, { method: 'PUT', body: JSON.stringify({ nome }) }),
  deletePasta: (id) => fetchJson(`/api/pastas/${id}`, { method: 'DELETE' }),
  moverParaPasta: (id, data) => fetchJson(`/api/pastas/${id}/mover`, { method: 'POST', body: JSON.stringify(data) }),

  // Templates
  getTemplateNames: () => fetchJson('/api/templates'),
  getTemplate: (nome) => fetchJson(`/api/templates?nome=${encodeURIComponent(nome)}`),
  saveTemplate: (nome, templates) => fetchJson('/api/templates', { method: 'POST', body: JSON.stringify({ nome, templates }) }),
  deleteTemplate: (nome) => fetchJson(`/api/templates/${encodeURIComponent(nome)}`, { method: 'DELETE' }),

  // A/B
  getAB: (id) => fetchJson(`/api/links/${id}/ab`),
  saveAB: (id, data) => fetchJson(`/api/links/${id}/ab`, { method: 'POST', body: JSON.stringify(data) }),
  deleteAB: (id) => fetchJson(`/api/links/${id}/ab`, { method: 'DELETE' }),
  getABStats: (id) => fetchJson(`/api/stats/${id}/ab`),

  // Link Groups
  getLinkGroups: () => fetchJson('/api/link-groups'),
  createLinkGroup: (data) => fetchJson('/api/link-groups', { method: 'POST', body: JSON.stringify(data) }),
  updateLinkGroup: (id, data) => fetchJson(`/api/link-groups/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  deleteLinkGroup: (id) => fetchJson(`/api/link-groups/${id}`, { method: 'DELETE' }),
  getLinkGroupStats: (id, dias = 30) => fetchJson(`/api/link-groups/${id}/stats?dias=${dias}`),

  // YouTube
  getCanais: () => fetchJson('/api/youtube/canais'),
  addCanal: (data) => fetchJson('/api/youtube/canais', { method: 'POST', body: JSON.stringify(data) }),
  updateCanal: (id, data) => fetchJson(`/api/youtube/canais/${id}`, { method: 'PUT', body: JSON.stringify(data) }),
  removeCanal: (id) => fetchJson(`/api/youtube/canais/${id}`, { method: 'DELETE' }),
  getVideos: (channelId, dias = 30) => fetchJson(`/api/youtube/videos/${channelId}?dias=${dias}&max_results=50`),

  // Hotmart
  syncHotmart: () => fetchJson('/api/hotmart/sync', { method: 'POST', body: '{}' }),

  // Auth
  logout: () => fetchJson('/api/auth/logout', { method: 'POST' }),
};
