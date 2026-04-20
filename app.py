from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from user_agents import parse as parse_ua
from urllib.parse import urlparse, urlencode, parse_qs, urlunparse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
import bcrypt as _bcrypt
import httpx
import os
import random

from database import (
    init_db, criar_link, buscar_link_por_slug, listar_links,
    atualizar_link, deletar_link, registrar_clique,
    obter_stats_link, obter_stats_geral,
    registrar_pageview, atualizar_pageview,
    obter_stats_pageviews, obter_stats_vendas, obter_stats_funil,
    criar_ab_test, obter_ab_test, atualizar_ab_test, deletar_ab_test,
    obter_stats_ab, listar_ab_tests, criar_links_em_lote,
    listar_landing_pages, obter_stats_pageviews_por_pagina,
    obter_stats_videos, obter_grupos_videos, obter_resumo_por_grupo,
    listar_links_com_funil, obter_detalhes_link,
    listar_templates, salvar_templates, listar_nomes_templates, deletar_template,
    obter_vendas_por_link,
    listar_canais, adicionar_canal, atualizar_canal, remover_canal,
    listar_product_groups, criar_product_group, atualizar_product_group, deletar_product_group,
    listar_link_groups, criar_link_group, atualizar_link_group, deletar_link_group,
    listar_pastas, criar_pasta, renomear_pasta, deletar_pasta,
    mover_links_para_pasta, contar_links_por_pasta,
    obter_grupos_por_pasta, obter_grupos_sem_pasta
)
from hotmart import sync_vendas, processar_webhook, HOTMART_HOTTOK
import csv
import io
from youtube import buscar_canal, buscar_videos_canal
from insights import gerar_insights

# ─── Inicialização ────────────────────────────────────────────
init_db()

app = FastAPI(title="Link Tracker", docs_url=None, redoc_url=None)

# CORS para o tracker.js funcionar de qualquer domínio
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
)

# Servir arquivos estáticos (tracker.js)
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
os.makedirs(STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

GEOIP_CACHE = {}

# ─── Autenticação ────────────────────────────────────────────
DASH_USER = os.environ.get("DASHBOARD_USER", "admin")
DASH_PASSWORD = os.environ.get("DASHBOARD_PASSWORD", "")
DASH_SECRET = os.environ.get("DASHBOARD_SECRET", "troque-esta-chave-secreta")
AUTH_ENABLED = bool(DASH_PASSWORD)
serializer = URLSafeTimedSerializer(DASH_SECRET)


def verificar_sessao(request: Request):
    if not AUTH_ENABLED:
        return True
    token = request.cookies.get("session")
    if not token:
        return False
    try:
        data = serializer.loads(token, max_age=604800)  # 7 dias
        return data.get("user") == DASH_USER
    except (BadSignature, SignatureExpired):
        return False


# ─── Helpers ──────────────────────────────────────────────────

async def detectar_geo(ip: str):
    if ip in GEOIP_CACHE:
        return GEOIP_CACHE[ip]
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(f"http://ip-api.com/json/{ip}?fields=country,city")
            data = resp.json()
            resultado = {"pais": data.get("country", ""), "cidade": data.get("city", "")}
    except Exception:
        resultado = {"pais": "", "cidade": ""}
    GEOIP_CACHE[ip] = resultado
    if len(GEOIP_CACHE) > 10000:
        GEOIP_CACHE.clear()
    return resultado


def detectar_dispositivo(user_agent_str: str):
    ua = parse_ua(user_agent_str)
    if ua.is_mobile:
        dispositivo = "Mobile"
    elif ua.is_tablet:
        dispositivo = "Tablet"
    else:
        dispositivo = "Desktop"
    navegador = ua.browser.family or "Desconhecido"
    return dispositivo, navegador


# ─── Login ───────────────────────────────────────────────────

@app.get("/login")
async def login_page():
    return HTMLResponse(LOGIN_HTML)


@app.post("/api/auth/login")
async def api_login(request: Request):
    data = await request.json()
    user = data.get("user", "")
    password = data.get("password", "")
    if not AUTH_ENABLED:
        return JSONResponse({"ok": True})
    if user == DASH_USER and _bcrypt.checkpw(password.encode(), DASH_PASSWORD.encode()):
        token = serializer.dumps({"user": user})
        resp = JSONResponse({"ok": True})
        resp.set_cookie("session", token, httponly=True, samesite="lax", max_age=604800)
        return resp
    return JSONResponse({"ok": False, "erro": "Usuário ou senha incorretos"}, status_code=401)


@app.post("/api/auth/logout")
async def api_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("session")
    return resp


# ─── Dashboard (React) ────────────────────────────────────────

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend_dist")
if os.path.exists(FRONTEND_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIR, "assets")), name="frontend-assets")


@app.get("/")
async def root():
    return RedirectResponse(url="/dashboard")


@app.get("/dashboard")
async def dashboard(request: Request):
    if not verificar_sessao(request):
        return RedirectResponse(url="/login")
    # Servir React build se existir, senão HTML inline
    react_index = os.path.join(FRONTEND_DIR, "index.html") if os.path.exists(FRONTEND_DIR) else None
    if react_index and os.path.exists(react_index):
        with open(react_index, 'r', encoding='utf-8') as f:
            return HTMLResponse(f.read(), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
    return HTMLResponse(DASHBOARD_HTML, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})


# Dashboard legado (v1)
@app.get("/v1")
async def dashboard_v1(request: Request):
    if not verificar_sessao(request):
        return RedirectResponse(url="/login")
    return HTMLResponse(DASHBOARD_HTML)


# ─── API Links ───────────────────────────────────────────────

@app.get("/api/links")
async def api_listar_links(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(listar_links())


@app.post("/api/links")
async def api_criar_link(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    slug = data.get("slug", "").strip().lower().replace(" ", "-")
    url_destino = data.get("url_destino", "").strip()
    titulo = data.get("titulo", "").strip()
    grupo = data.get("grupo", "").strip()

    if not slug or not url_destino:
        return JSONResponse({"erro": "slug e url_destino são obrigatórios"}, status_code=400)

    if not url_destino.startswith("http"):
        url_destino = "https://" + url_destino

    repassar_params = data.get("repassar_params", 1)
    ok = criar_link(slug, url_destino, titulo, grupo, repassar_params)
    if not ok:
        return JSONResponse({"erro": "Slug já existe"}, status_code=409)

    return JSONResponse({"mensagem": "Link criado com sucesso", "slug": slug})


@app.put("/api/links/{link_id}")
async def api_atualizar_link(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    atualizar_link(
        link_id,
        slug=data.get("slug"),
        url_destino=data.get("url_destino"),
        titulo=data.get("titulo"),
        grupo=data.get("grupo"),
        repassar_params=data.get("repassar_params"),
        data_postagem=data.get("data_postagem")
    )
    return JSONResponse({"mensagem": "Link atualizado"})


@app.delete("/api/links/{link_id}")
async def api_deletar_link(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    deletar_link(link_id)
    return JSONResponse({"mensagem": "Link removido"})


@app.get("/api/stats/{link_id}")
async def api_stats_link(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(obter_stats_link(link_id))


@app.get("/api/stats")
async def api_stats_geral(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(obter_stats_geral())


# ─── API Links Enriched (tabela unificada) ───────────────────

@app.get("/api/links/enriched")
async def api_links_enriched(request: Request, dias: int = 30, grupo: str = None,
                              ordenar: str = "cliques", ordem: str = "desc", busca: str = None,
                              folder_id: int = None):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(listar_links_com_funil(dias=dias, grupo=grupo, ordenar=ordenar, ordem=ordem, busca=busca, folder_id=folder_id))


@app.get("/api/links/{link_id}/detail")
async def api_link_detail(link_id: int, request: Request, dias: int = 30):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    detalhes = obter_detalhes_link(link_id, dias=dias)
    # Buscar slug para dados de vendas
    from database import get_db
    conn = get_db()
    slug_row = conn.execute("SELECT slug FROM links WHERE id = ?", (link_id,)).fetchone()
    conn.close()
    if slug_row:
        detalhes["vendas"] = obter_vendas_por_link(slug_row["slug"], dias=dias)
    return JSONResponse(detalhes)


# ─── API Tracking (para o tracker.js) ────────────────────────

@app.post("/api/track/pageview")
async def api_track_pageview(request: Request):
    data = await request.json()
    session_id = data.get("session_id", "")
    if not session_id:
        return JSONResponse({"erro": "session_id obrigatório"}, status_code=400)

    # Tentar vincular ao link_id via utm_campaign
    link_id = None
    utm_campaign = data.get("utm_campaign", "")
    if utm_campaign:
        link = buscar_link_por_slug(utm_campaign)
        if link:
            link_id = link["id"]

    pv_id = registrar_pageview(
        session_id=session_id,
        link_id=link_id,
        url_pagina=data.get("url_pagina", ""),
        dispositivo=data.get("dispositivo", ""),
        utm_source=data.get("utm_source", ""),
        utm_medium=data.get("utm_medium", ""),
        utm_campaign=utm_campaign,
        utm_content=data.get("utm_content", "")
    )
    return JSONResponse({"ok": True, "id": pv_id})


@app.post("/api/track/scroll")
async def api_track_scroll(request: Request):
    data = await request.json()
    session_id = data.get("session_id", "")
    if not session_id:
        return JSONResponse({"erro": "session_id obrigatório"}, status_code=400)

    atualizar_pageview(
        session_id=session_id,
        scroll_max=data.get("scroll_max"),
        tempo_segundos=data.get("tempo_segundos")
    )
    return JSONResponse({"ok": True})


@app.post("/api/track/checkout-click")
async def api_track_checkout(request: Request):
    data = await request.json()
    session_id = data.get("session_id", "")
    if not session_id:
        return JSONResponse({"erro": "session_id obrigatório"}, status_code=400)

    atualizar_pageview(session_id=session_id, checkout_clicado=True)
    return JSONResponse({"ok": True})


# ─── API Pageviews/Vendas/Funil ──────────────────────────────

@app.get("/api/pageviews")
async def api_pageviews_stats(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(obter_stats_pageviews())


@app.get("/api/vendas")
async def api_vendas_stats(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(obter_stats_vendas())


@app.get("/api/funil")
async def api_funil(request: Request, dias: int = 30, utm_campaign: str = None, grupo: str = None):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    funil = obter_stats_funil(dias=dias, utm_campaign=utm_campaign)
    # Adicionar cliques por país
    from database import get_db
    conn = get_db()
    where_dias = f"AND c.data_hora >= datetime('now', '-{dias} days')"
    extra = ""
    params = []
    if grupo:
        extra = " AND l.grupo = ?"
        params = [grupo]
    rows = conn.execute(f"""
        SELECT c.pais, COUNT(*) as total FROM cliques c
        LEFT JOIN links l ON l.id = c.link_id
        WHERE c.pais != '' {where_dias} {extra}
        GROUP BY c.pais ORDER BY total DESC LIMIT 20
    """, params).fetchall()
    funil["por_pais"] = [dict(r) for r in rows]

    # Top links por cliques
    rows2 = conn.execute(f"""
        SELECT l.slug, l.titulo, l.grupo, COUNT(c.id) as cliques FROM cliques c
        JOIN links l ON l.id = c.link_id
        WHERE l.ativo = 1 {where_dias} {extra}
        GROUP BY l.id ORDER BY cliques DESC LIMIT 10
    """, params).fetchall()
    funil["top_links"] = [dict(r) for r in rows2]

    # Cliques por dia
    rows3 = conn.execute(f"""
        SELECT date(c.data_hora) as dia, COUNT(*) as total FROM cliques c
        LEFT JOIN links l ON l.id = c.link_id
        WHERE 1=1 {where_dias} {extra}
        GROUP BY dia ORDER BY dia
    """, params).fetchall()
    funil["por_dia"] = [dict(r) for r in rows3]

    # Dispositivos
    rows4 = conn.execute(f"""
        SELECT c.dispositivo, COUNT(*) as total FROM cliques c
        LEFT JOIN links l ON l.id = c.link_id
        WHERE c.dispositivo != '' {where_dias} {extra}
        GROUP BY c.dispositivo ORDER BY total DESC
    """, params).fetchall()
    funil["dispositivos"] = [dict(r) for r in rows4]

    conn.close()
    return JSONResponse(funil)


# ─── API Hotmart ─────────────────────────────────────────────

@app.post("/api/hotmart/webhook")
async def api_hotmart_webhook(request: Request):
    import json
    data = await request.json()
    # Log temporário para debug
    try:
        log_path = os.path.join(STATIC_DIR, "..", "dados", "webhook_log.json")
        logs = []
        if os.path.exists(log_path):
            with open(log_path, "r") as f:
                try: logs = json.load(f)
                except: logs = []
        logs.append(data)
        if len(logs) > 20:
            logs = logs[-20:]
        with open(log_path, "w") as f:
            json.dump(logs, f, indent=2)
    except: pass
    ok, msg = processar_webhook(data)
    status = 200 if ok else 400
    return JSONResponse({"ok": ok, "mensagem": msg}, status_code=status)


@app.post("/api/hotmart/sync")
async def api_hotmart_sync(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    try:
        data = await request.json()
    except Exception:
        data = {}
    dias = data.get("dias", 30)
    try:
        total = await sync_vendas(dias=dias)
        return JSONResponse({"ok": True, "sincronizadas": total})
    except Exception as e:
        return JSONResponse({"ok": False, "erro": str(e)}, status_code=500)


# ─── API Insights (Claude) ───────────────────────────────────

@app.post("/api/insights")
async def api_insights(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    pergunta = data.get("pergunta", "")
    dias = data.get("dias", 30)
    try:
        resposta = await gerar_insights(pergunta=pergunta, dias=dias)
        return JSONResponse({"ok": True, "resposta": resposta})
    except Exception as e:
        return JSONResponse({"ok": False, "erro": str(e)}, status_code=500)


# ─── API Landing Pages ──────────────────────────────────────

@app.get("/api/landing-pages")
async def api_landing_pages(request: Request, dias: int = 30):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(listar_landing_pages(dias=dias))


@app.get("/api/landing-pages/stats")
async def api_landing_page_stats(request: Request, url: str = "", dias: int = 30):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    if not url:
        return JSONResponse(obter_stats_pageviews(dias=dias))
    return JSONResponse(obter_stats_pageviews_por_pagina(url, dias=dias))


# ─── API Vídeos ─────────────────────────────────────────────

@app.get("/api/videos")
async def api_videos(request: Request, dias: int = 30, grupo: str = None,
                     ordenar: str = "cliques", ordem: str = "desc"):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(obter_stats_videos(dias=dias, grupo=grupo, ordenar=ordenar, ordem=ordem))


@app.get("/api/videos/grupos")
async def api_videos_grupos(request: Request, dias: int = 30):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse({
        "grupos": obter_grupos_videos(dias=dias),
        "resumo": obter_resumo_por_grupo(dias=dias)
    })


# ─── API A/B Testing ────────────────────────────────────────

@app.post("/api/links/{link_id}/ab")
async def api_criar_ab(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    url_variante_b = data.get("url_variante_b", "").strip()
    ratio_a = data.get("ratio_a", 50)
    if not url_variante_b:
        return JSONResponse({"erro": "url_variante_b é obrigatório"}, status_code=400)
    if not url_variante_b.startswith("http"):
        url_variante_b = "https://" + url_variante_b
    criar_ab_test(link_id, url_variante_b, ratio_a)
    return JSONResponse({"ok": True, "mensagem": "Teste A/B criado"})


@app.get("/api/links/{link_id}/ab")
async def api_obter_ab(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    ab = obter_ab_test(link_id)
    if not ab:
        return JSONResponse({"ab": None})
    return JSONResponse({"ab": ab})


@app.put("/api/links/{link_id}/ab")
async def api_atualizar_ab(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    atualizar_ab_test(
        link_id,
        url_variante_b=data.get("url_variante_b"),
        ratio_a=data.get("ratio_a"),
        ativo=data.get("ativo")
    )
    return JSONResponse({"ok": True})


@app.delete("/api/links/{link_id}/ab")
async def api_deletar_ab(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    deletar_ab_test(link_id)
    return JSONResponse({"ok": True})


@app.get("/api/stats/{link_id}/ab")
async def api_stats_ab(link_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(obter_stats_ab(link_id))


# ─── API Grupos de Produtos ─────────────────────────────────

@app.get("/api/product-groups")
async def api_product_groups(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(listar_product_groups())


@app.post("/api/product-groups")
async def api_create_product_group(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    nome = data.get("nome", "").strip()
    produtos = data.get("produtos", [])
    if not nome:
        return JSONResponse({"erro": "Nome obrigatório"}, status_code=400)
    gid = criar_product_group(nome, produtos)
    return JSONResponse({"ok": True, "id": gid})


@app.put("/api/product-groups/{group_id}")
async def api_update_product_group(group_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    atualizar_product_group(group_id, data.get("nome", ""), data.get("produtos", []))
    return JSONResponse({"ok": True})


@app.delete("/api/product-groups/{group_id}")
async def api_delete_product_group(group_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    deletar_product_group(group_id)
    return JSONResponse({"ok": True})


# ─── API Grupos de Links ────────────────────────────────────

@app.get("/api/link-groups")
async def api_link_groups(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(listar_link_groups())


@app.post("/api/link-groups")
async def api_create_link_group(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    nome = (data.get("nome") or "").strip()
    if not nome:
        return JSONResponse({"erro": "Nome obrigatório"}, status_code=400)
    gid = criar_link_group(nome, data.get("padrao", ""), data.get("slugs_extras", []), data.get("slugs_excluidos", []))
    return JSONResponse({"ok": True, "id": gid})


@app.put("/api/link-groups/{group_id}")
async def api_update_link_group(group_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    atualizar_link_group(group_id, data.get("nome", ""), data.get("padrao", ""), data.get("slugs_extras", []), data.get("slugs_excluidos", []))
    return JSONResponse({"ok": True})


@app.delete("/api/link-groups/{group_id}")
async def api_delete_link_group(group_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    deletar_link_group(group_id)
    return JSONResponse({"ok": True})


@app.get("/api/link-groups/{group_id}/stats")
async def api_link_group_stats(group_id: int, request: Request, dias: int = 30):
    """Retorna métricas agregadas + breakdown por slug + por dia do grupo de links."""
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    from database import get_db
    groups = listar_link_groups()
    group = next((g for g in groups if g["id"] == group_id), None)
    if not group:
        return JSONResponse({"erro": "Grupo não encontrado"}, status_code=404)
    slugs = group["slugs_resolvidos"]
    if not slugs:
        return JSONResponse({
            "grupo": group, "por_slug": [], "por_dia": [],
            "total_cliques": 0, "total_pageviews": 0, "total_checkout": 0,
            "total_vendas": 0, "total_receita": 0, "total_reembolsos": 0
        })
    conn = get_db()
    placeholders = ",".join("?" * len(slugs))
    # Pega links ativos
    link_rows = conn.execute(f"SELECT id, slug, titulo, data_postagem FROM links WHERE slug IN ({placeholders}) AND ativo = 1", slugs).fetchall()
    link_ids = [r["id"] for r in link_rows]
    if not link_ids:
        conn.close()
        return JSONResponse({
            "grupo": group, "por_slug": [], "por_dia": [],
            "total_cliques": 0, "total_pageviews": 0, "total_checkout": 0,
            "total_vendas": 0, "total_receita": 0, "total_reembolsos": 0
        })
    id_placeholders = ",".join("?" * len(link_ids))
    # Por slug
    por_slug = []
    for lr in link_rows:
        lid = lr["id"]
        cliques = conn.execute(f"SELECT COUNT(*) FROM cliques WHERE link_id = ? AND data_hora >= datetime('now', '-{dias} days')", (lid,)).fetchone()[0]
        pv = conn.execute(f"SELECT COUNT(*) FROM pageviews WHERE link_id = ? AND data_hora >= datetime('now', '-{dias} days')", (lid,)).fetchone()[0]
        ck = conn.execute(f"SELECT COUNT(*) FROM pageviews WHERE link_id = ? AND checkout_clicado = 1 AND data_hora >= datetime('now', '-{dias} days')", (lid,)).fetchone()[0]
        vendas_row = conn.execute(
            f"SELECT COUNT(*), COALESCE(SUM(CASE WHEN moeda = 'USD' OR moeda IS NULL OR moeda = '' THEN valor ELSE 0 END), 0) FROM vendas WHERE utm_source = ? AND status IN ('APPROVED','COMPLETE') AND data_venda >= datetime('now', '-{dias} days')",
            (lr["slug"],)
        ).fetchone()
        reemb = conn.execute(
            f"SELECT COUNT(*) FROM vendas WHERE utm_source = ? AND status IN ('REFUNDED','CHARGEBACK') AND data_venda >= datetime('now', '-{dias} days')",
            (lr["slug"],)
        ).fetchone()[0]
        por_slug.append({
            "slug": lr["slug"], "titulo": lr["titulo"], "data_postagem": lr["data_postagem"],
            "cliques": cliques, "pageviews": pv, "checkout_clicks": ck,
            "vendas": vendas_row[0], "receita": vendas_row[1], "reembolsos": reemb
        })
    # Por dia (agregado do grupo)
    por_dia = conn.execute(f"""
        SELECT date(c.data_hora) as dia,
            COUNT(c.id) as cliques
        FROM cliques c WHERE c.link_id IN ({id_placeholders}) AND c.data_hora >= datetime('now', '-{dias} days')
        GROUP BY dia ORDER BY dia
    """, link_ids).fetchall()
    por_dia_map = {r["dia"]: {"dia": r["dia"], "cliques": r["cliques"], "vendas": 0, "receita": 0} for r in por_dia}
    # Adiciona vendas por dia
    vendas_dia = conn.execute(f"""
        SELECT date(data_venda) as dia, COUNT(*) as vendas,
            COALESCE(SUM(CASE WHEN moeda = 'USD' OR moeda IS NULL OR moeda = '' THEN valor ELSE 0 END), 0) as receita
        FROM vendas WHERE utm_source IN ({placeholders}) AND status IN ('APPROVED','COMPLETE')
            AND data_venda >= datetime('now', '-{dias} days')
        GROUP BY dia ORDER BY dia
    """, slugs).fetchall()
    for r in vendas_dia:
        if r["dia"] not in por_dia_map:
            por_dia_map[r["dia"]] = {"dia": r["dia"], "cliques": 0, "vendas": 0, "receita": 0}
        por_dia_map[r["dia"]]["vendas"] = r["vendas"]
        por_dia_map[r["dia"]]["receita"] = r["receita"]
    conn.close()
    return JSONResponse({
        "grupo": group,
        "por_slug": por_slug,
        "por_dia": sorted(por_dia_map.values(), key=lambda x: x["dia"]),
        "total_cliques": sum(p["cliques"] for p in por_slug),
        "total_pageviews": sum(p["pageviews"] for p in por_slug),
        "total_checkout": sum(p["checkout_clicks"] for p in por_slug),
        "total_vendas": sum(p["vendas"] for p in por_slug),
        "total_receita": sum(p["receita"] for p in por_slug),
        "total_reembolsos": sum(p["reembolsos"] for p in por_slug),
    })


@app.get("/api/vendas/by-group/{group_id}")
async def api_vendas_by_group(group_id: int, request: Request, dias: int = 30, data_inicio: str = None, data_fim: str = None):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    groups = listar_product_groups()
    group = next((g for g in groups if g["id"] == group_id), None)
    if not group:
        return JSONResponse({"erro": "Grupo não encontrado"}, status_code=404)
    produtos = "|".join(group["produtos"])
    return JSONResponse(await api_vendas_dashboard_internal(dias, produtos, data_inicio, data_fim))


async def api_vendas_dashboard_internal(dias, produtos_str, data_inicio=None, data_fim=None):
    """Versão interna sem request pra reuso."""
    from database import get_db
    conn = get_db()
    where = "WHERE 1=1"
    params = []
    if data_inicio and data_fim:
        where += " AND data_venda >= ? AND data_venda <= ?"
        params.extend([data_inicio + ' 00:00:00', data_fim + ' 23:59:59'])
    elif dias:
        where += f" AND data_venda >= datetime('now', '-{dias} days')"
    if produtos_str:
        prod_list = produtos_str.split('|')
        placeholders = ','.join('?' * len(prod_list))
        where += f" AND produto IN ({placeholders})"
        params.extend(prod_list)
    stats = {}
    stats["faturamento"] = conn.execute(f"SELECT COALESCE(SUM(valor),0) FROM vendas {where} AND status IN ('APPROVED','COMPLETE') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '')", params).fetchone()[0]
    stats["total_vendas"] = conn.execute(f"SELECT COUNT(*) FROM vendas {where} AND status IN ('APPROVED','COMPLETE')", params).fetchone()[0]
    stats["reembolsos"] = conn.execute(f"SELECT COUNT(*) FROM vendas {where} AND status IN ('REFUNDED','CHARGEBACK')", params).fetchone()[0]
    stats["chargebacks"] = conn.execute(f"SELECT COUNT(*) FROM vendas {where} AND status = 'CHARGEBACK'", params).fetchone()[0]
    rows = conn.execute(f"SELECT date(data_venda) as dia, SUM(CASE WHEN status IN ('APPROVED','COMPLETE') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '') THEN valor ELSE 0 END) as faturamento, SUM(CASE WHEN status IN ('APPROVED','COMPLETE') THEN 1 ELSE 0 END) as vendas FROM vendas {where} GROUP BY dia ORDER BY dia", params).fetchall()
    stats["por_dia"] = [dict(r) for r in rows]
    # Breakdown por produto dentro do grupo
    rows = conn.execute(f"""SELECT produto,
        SUM(CASE WHEN status IN ('APPROVED','COMPLETE') THEN 1 ELSE 0 END) as aprovadas,
        SUM(CASE WHEN status IN ('APPROVED','COMPLETE') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '') THEN valor ELSE 0 END) as faturamento,
        SUM(CASE WHEN status IN ('REFUNDED','CHARGEBACK') THEN 1 ELSE 0 END) as reembolsos
        FROM vendas {where} GROUP BY produto ORDER BY faturamento DESC""", params).fetchall()
    stats["por_produto"] = [dict(r) for r in rows]
    conn.close()
    return stats


# ─── API Importação CSV ─────────────────────────────────────

@app.post("/api/vendas/import-csv")
async def api_import_csv(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    from fastapi import UploadFile, File
    form = await request.form()
    file = form.get("file")
    if not file:
        return JSONResponse({"erro": "Arquivo CSV obrigatório"}, status_code=400)

    content = await file.read()
    # Tentar decodings
    for enc in ['utf-8-sig', 'utf-8', 'cp1252', 'latin-1']:
        try:
            text = content.decode(enc)
            break
        except:
            continue

    reader = csv.DictReader(io.StringIO(text), delimiter=';')
    status_map = {
        "Aprovado": "APPROVED", "Completo": "COMPLETE",
        "Cancelado": "CANCELED", "Reembolsado": "REFUNDED",
        "Chargeback": "CHARGEBACK", "Atrasado": "DELAYED",
    }
    from database import registrar_venda

    def find_col(row, *names):
        """Busca coluna por nome parcial (resolve problemas de encoding)."""
        for key in row:
            kl = key.lower()
            for name in names:
                if name.lower() in kl:
                    return row[key]
        return ''

    imported = 0
    skipped = 0
    for row in reader:
        first_key = list(row.keys())[0]
        produto = row.get(first_key, '')
        transaction_id = find_col(row, 'transa')
        if not transaction_id:
            skipped += 1
            continue

        status_csv = row.get('Status', '')
        status = status_map.get(status_csv, status_csv.upper() if status_csv else '')

        valor_str = find_col(row, 'faturamento l') or find_col(row, 'oferta')
        try:
            valor = float(valor_str.replace(',', '.')) if valor_str else 0
        except:
            valor = 0

        moeda = find_col(row, 'moeda de recebimento') or 'USD'
        email = row.get('Email', '')
        nome = find_col(row, 'nome')
        if nome == produto:
            nome = ''
        # Buscar nome do comprador (campo 19, depois do Status)
        keys = list(row.keys())
        if len(keys) > 19:
            nome = row.get(keys[19], '')

        pais = find_col(row, 'pa')
        # Evitar pegar 'Meio de Pagamento'
        if pais and ('pagamento' in pais.lower() or 'hotpay' in pais.lower()):
            pais = find_col(row, 'endere') # fallback

        # País correto: campo 26
        if len(keys) > 26:
            pais = row.get(keys[26], '')

        data_venda_raw = find_col(row, 'data de venda')
        data_venda = ''
        if data_venda_raw:
            try:
                from datetime import datetime
                dt = datetime.strptime(data_venda_raw, '%d/%m/%Y %H:%M:%S')
                data_venda = dt.strftime('%Y-%m-%d %H:%M:%S')
            except:
                data_venda = data_venda_raw

        origem = find_col(row, 'origem de checkout')
        utm_source = ''
        if origem and not origem.startswith('HOTMART') and not origem.startswith('pv_'):
            utm_source = origem

        ok = registrar_venda(
            transaction_id=transaction_id,
            produto=produto,
            valor=valor,
            moeda=moeda,
            status=status,
            comprador_email=email,
            comprador_nome=nome,
            pais=pais,
            data_venda=data_venda,
            utm_source=utm_source,
            utm_campaign=''
        )
        imported += 1

    return JSONResponse({"ok": True, "importadas": imported, "ignoradas": skipped})


# ─── API Vendas Agrupadas (para Dashboard HotDash) ──────────

@app.get("/api/vendas/dashboard")
async def api_vendas_dashboard(request: Request, dias: int = 30, produtos: str = None, status: str = None, data_inicio: str = None, data_fim: str = None):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    from database import get_db
    conn = get_db()

    # Filtro base (sem status - para métricas cruzadas)
    where_base = "WHERE 1=1"
    params_base = []

    if data_inicio and data_fim:
        where_base += " AND data_venda >= ? AND data_venda <= ?"
        params_base.extend([data_inicio + ' 00:00:00', data_fim + ' 23:59:59'])
    elif dias:
        where_base += f" AND data_venda >= datetime('now', '-{dias} days')"
    if produtos:
        prod_list = produtos.split('|')
        placeholders = ','.join('?' * len(prod_list))
        where_base += f" AND produto IN ({placeholders})"
        params_base.extend(prod_list)

    # Métricas gerais (sempre sem filtro de status pra ver tudo)
    stats = {}
    stats["faturamento"] = conn.execute(
        f"SELECT COALESCE(SUM(valor), 0) FROM vendas {where_base} AND status IN ('APPROVED','COMPLETE') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '')", params_base
    ).fetchone()[0]
    stats["total_vendas"] = conn.execute(
        f"SELECT COUNT(*) FROM vendas {where_base} AND status IN ('APPROVED','COMPLETE')", params_base
    ).fetchone()[0]
    stats["reembolsos"] = conn.execute(
        f"SELECT COUNT(*) FROM vendas {where_base} AND status IN ('REFUNDED','CHARGEBACK')", params_base
    ).fetchone()[0]
    stats["cancelamentos"] = conn.execute(
        f"SELECT COUNT(*) FROM vendas {where_base} AND status = 'CANCELED'", params_base
    ).fetchone()[0]
    total_all = conn.execute(f"SELECT COUNT(*) FROM vendas {where_base}", params_base).fetchone()[0]
    total_aprovadas = stats["total_vendas"]
    stats["taxa_reembolso"] = round(stats["reembolsos"] / (total_aprovadas + stats["reembolsos"]) * 100, 1) if (total_aprovadas + stats["reembolsos"]) > 0 else 0
    stats["vendas_aprovadas"] = stats["total_vendas"]
    stats["total_transacoes"] = total_all

    # Por dia (para gráfico)
    rows = conn.execute(f"""
        SELECT date(data_venda) as dia,
            SUM(CASE WHEN status IN ('APPROVED','COMPLETE') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '') THEN valor ELSE 0 END) as faturamento,
            SUM(CASE WHEN status IN ('APPROVED','COMPLETE') THEN 1 ELSE 0 END) as vendas,
            SUM(CASE WHEN status IN ('REFUNDED','CHARGEBACK') THEN 1 ELSE 0 END) as reembolsos,
            SUM(CASE WHEN status IN ('REFUNDED','CHARGEBACK') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '') THEN valor ELSE 0 END) as valor_reembolsos
        FROM vendas {where_base}
        GROUP BY dia ORDER BY dia
    """, params_base).fetchall()
    stats["por_dia"] = [dict(r) for r in rows]

    # Por produto
    rows = conn.execute(f"""
        SELECT produto, COUNT(*) as total,
            SUM(CASE WHEN status IN ('APPROVED','COMPLETE') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '') THEN valor ELSE 0 END) as faturamento,
            SUM(CASE WHEN status IN ('APPROVED','COMPLETE') THEN 1 ELSE 0 END) as aprovadas,
            SUM(CASE WHEN status IN ('REFUNDED','CHARGEBACK') THEN 1 ELSE 0 END) as reembolsos
        FROM vendas {where_base}
        GROUP BY produto ORDER BY faturamento DESC
    """, params_base).fetchall()
    stats["por_produto"] = [dict(r) for r in rows]

    # Por país
    rows = conn.execute(f"""
        SELECT pais, COUNT(*) as total,
            SUM(CASE WHEN status IN ('APPROVED','COMPLETE') AND (moeda = 'USD' OR moeda IS NULL OR moeda = '') THEN valor ELSE 0 END) as faturamento
        FROM vendas {where_base} AND pais != '' AND status IN ('APPROVED','COMPLETE')
        GROUP BY pais ORDER BY faturamento DESC LIMIT 15
    """, params_base).fetchall()
    stats["por_pais"] = [dict(r) for r in rows]

    # Lista de produtos únicos (para filtro)
    rows = conn.execute("SELECT DISTINCT produto FROM vendas WHERE produto != '' ORDER BY produto").fetchall()
    stats["produtos_lista"] = [r["produto"] for r in rows]

    conn.close()
    return JSONResponse(stats)


# ─── API YouTube ────────────────────────────────────────────

@app.get("/api/youtube/canais")
async def api_youtube_canais(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    return JSONResponse(listar_canais())


@app.post("/api/youtube/canais")
async def api_youtube_add_canal(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    channel_id = data.get("channel_id", "").strip()
    tag = data.get("tag", "").strip()
    slug_pagina = data.get("slug_pagina", "").strip()
    if not channel_id:
        return JSONResponse({"erro": "channel_id obrigatório"}, status_code=400)
    # Extrair channel_id de URL se necessário
    if "youtube.com/channel/" in channel_id:
        channel_id = channel_id.split("youtube.com/channel/")[1].split("/")[0].split("?")[0]
    # Buscar dados do canal
    info = await buscar_canal(channel_id)
    if not info:
        return JSONResponse({"erro": "Canal não encontrado ou API key inválida"}, status_code=404)
    ok = adicionar_canal(channel_id, info["nome"], tag, slug_pagina, info["thumb"], info["inscritos"], info["total_videos"])
    if not ok:
        return JSONResponse({"erro": "Canal já cadastrado"}, status_code=409)
    return JSONResponse({"ok": True, "canal": info})


@app.put("/api/youtube/canais/{channel_id}")
async def api_youtube_update_canal(channel_id: str, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    tag = data.get("tag", "").strip()
    slug_pagina = data.get("slug_pagina", "").strip()
    atualizar_canal(channel_id, tag, slug_pagina)
    return JSONResponse({"ok": True})


@app.delete("/api/youtube/canais/{channel_id}")
async def api_youtube_remove_canal(channel_id: str, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    remover_canal(channel_id)
    return JSONResponse({"ok": True})


@app.get("/api/youtube/videos/{channel_id}")
async def api_youtube_videos(channel_id: str, request: Request, max_results: int = 30, dias: int = 30):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    from datetime import datetime, timedelta
    published_after = (datetime.utcnow() - timedelta(days=dias)).strftime("%Y-%m-%dT00:00:00Z")
    videos = await buscar_videos_canal(channel_id, max_results=max_results, published_after=published_after)
    return JSONResponse(videos)


# ─── API Grupos ─────────────────────────────────────────────

@app.get("/api/grupos")
async def api_grupos(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    from database import get_db
    conn = get_db()
    rows = conn.execute("""
        SELECT grupo, COUNT(*) as total FROM links
        WHERE ativo = 1 AND grupo != ''
        GROUP BY grupo ORDER BY grupo DESC
    """).fetchall()
    conn.close()
    return JSONResponse([{"grupo": r["grupo"], "total": r["total"]} for r in rows])


# ─── API Pastas ─────────────────────────────────────────────

@app.get("/api/pastas")
async def api_listar_pastas(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    pastas = listar_pastas()
    for p in pastas:
        p["total_links"] = contar_links_por_pasta(p["id"])
        p["grupos"] = obter_grupos_por_pasta(p["id"])
    return JSONResponse({"pastas": pastas, "grupos_soltos": obter_grupos_sem_pasta()})


@app.post("/api/pastas")
async def api_criar_pasta(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    nome = data.get("nome", "").strip()
    parent_id = data.get("parent_id")
    if not nome:
        return JSONResponse({"erro": "Nome obrigatório"}, status_code=400)
    folder_id = criar_pasta(nome, parent_id)
    return JSONResponse({"ok": True, "id": folder_id})


@app.put("/api/pastas/{folder_id}")
async def api_renomear_pasta(folder_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    renomear_pasta(folder_id, data.get("nome", ""))
    return JSONResponse({"ok": True})


@app.delete("/api/pastas/{folder_id}")
async def api_deletar_pasta(folder_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    deletar_pasta(folder_id)
    return JSONResponse({"ok": True})


@app.post("/api/pastas/{folder_id}/mover")
async def api_mover_para_pasta(folder_id: int, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    link_ids = data.get("link_ids")
    grupo = data.get("grupo")
    # folder_id=0 significa remover da pasta (colocar como NULL)
    real_folder_id = folder_id if folder_id > 0 else None
    mover_links_para_pasta(real_folder_id, link_ids=link_ids, grupo=grupo)
    return JSONResponse({"ok": True})


# ─── API Templates ──────────────────────────────────────────

@app.get("/api/templates")
async def api_listar_templates(request: Request, nome: str = None):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    if nome:
        return JSONResponse(listar_templates(nome))
    return JSONResponse({"nomes": listar_nomes_templates()})


@app.post("/api/templates")
async def api_salvar_templates(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    nome = data.get("nome", "").strip()
    if not nome:
        return JSONResponse({"erro": "Nome obrigatório"}, status_code=400)
    salvar_templates(nome, data.get("templates", []))
    return JSONResponse({"ok": True})


@app.delete("/api/templates/{nome}")
async def api_deletar_template(nome: str, request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    deletar_template(nome)
    return JSONResponse({"ok": True})


# ─── API Criação em Lote ─────────────────────────────────────

@app.post("/api/links/bulk")
async def api_criar_links_bulk(request: Request):
    if not verificar_sessao(request):
        return JSONResponse({"erro": "Não autorizado"}, status_code=401)
    data = await request.json()
    modo = data.get("modo", "manual")

    if modo == "automatico":
        quantidade = data.get("quantidade", 1)
        padrao_slug = data.get("padrao_slug", "link-{n}")
        inicio = data.get("inicio", 1)
        url_destino = data.get("url_destino", "").strip()
        titulo = data.get("titulo", "")
        grupo = data.get("grupo", "")
        repassar_params = data.get("repassar_params", 1)

        if not url_destino:
            return JSONResponse({"erro": "url_destino é obrigatório"}, status_code=400)
        if not url_destino.startswith("http"):
            url_destino = "https://" + url_destino
        if quantidade < 1 or quantidade > 500:
            return JSONResponse({"erro": "Quantidade deve ser entre 1 e 500"}, status_code=400)

        pad = len(str(inicio + quantidade - 1))
        links_data = []
        for i in range(quantidade):
            n = inicio + i
            slug = padrao_slug.replace("{n}", str(n).zfill(pad))
            links_data.append({
                "slug": slug.lower().replace(" ", "-"),
                "url_destino": url_destino,
                "titulo": titulo,
                "grupo": grupo,
                "repassar_params": repassar_params
            })

    elif modo == "manual":
        links = data.get("links", [])
        if len(links) > 50:
            return JSONResponse({"erro": "Máximo 50 links por vez"}, status_code=400)
        links_data = []
        for item in links:
            slug = item.get("slug", "").strip().lower().replace(" ", "-")
            url_destino = item.get("url_destino", "").strip()
            if not slug or not url_destino:
                continue
            if not url_destino.startswith("http"):
                url_destino = "https://" + url_destino
            links_data.append({
                "slug": slug,
                "url_destino": url_destino,
                "titulo": item.get("titulo", data.get("titulo", "")),
                "grupo": item.get("grupo", data.get("grupo", "")),
                "repassar_params": data.get("repassar_params", 1),
                "data_postagem": item.get("data_postagem", data.get("data_postagem", ""))
            })
    else:
        return JSONResponse({"erro": "Modo inválido"}, status_code=400)

    resultado = criar_links_em_lote(links_data)
    return JSONResponse({
        "ok": True,
        "criados": len(resultado["criados"]),
        "erros": resultado["erros"],
        "slugs": resultado["criados"]
    })


# ─── Redirecionamento (rota catch-all - DEVE SER A ÚLTIMA) ───

@app.get("/{slug}")
async def redirecionar(slug: str, request: Request):
    link = buscar_link_por_slug(slug)
    if not link:
        return HTMLResponse(
            "<h1>Link não encontrado</h1><p>Este link não existe ou foi desativado.</p>",
            status_code=404
        )

    ip = request.headers.get("x-forwarded-for", request.client.host or "").split(",")[0].strip()
    user_agent = request.headers.get("user-agent", "")
    referrer = request.headers.get("referer", "")
    params = dict(request.query_params)

    utm_source = params.get("utm_source", "")
    utm_medium = params.get("utm_medium", "")
    utm_campaign = params.get("utm_campaign", "")
    utm_content = params.get("utm_content", "")

    if not utm_source and params.get("src"):
        utm_source = params["src"]

    dispositivo, navegador = detectar_dispositivo(user_agent)
    geo = await detectar_geo(ip)

    # A/B Testing
    variante = ""
    url_destino = link["url_destino"]
    ab = obter_ab_test(link["id"])
    if ab and ab["ativo"]:
        if random.randint(1, 100) <= ab["ratio_a"]:
            variante = "A"
        else:
            variante = "B"
            url_destino = ab["url_variante_b"]

    registrar_clique(
        link_id=link["id"],
        pais=geo["pais"],
        cidade=geo["cidade"],
        dispositivo=dispositivo,
        navegador=navegador,
        referrer=referrer,
        utm_source=utm_source,
        utm_medium=utm_medium,
        utm_campaign=utm_campaign,
        utm_content=utm_content,
        variante=variante
    )
    # Sempre adicionar utm_campaign=slug para o tracker.js identificar o link
    parsed = urlparse(url_destino)
    existing_params = parse_qs(parsed.query)
    if "utm_campaign" not in existing_params:
        existing_params["utm_campaign"] = [link["slug"]]
    if link.get("repassar_params", 1) and params:
        for k, v in params.items():
            if k not in existing_params:
                existing_params[k] = [v]
        if utm_campaign and "src" not in existing_params:
            existing_params["src"] = [utm_campaign]
    new_query = urlencode({k: v[0] for k, v in existing_params.items()})
    url_destino = urlunparse(parsed._replace(query=new_query))

    return RedirectResponse(url=url_destino, status_code=302)


# ─── Template HTML do Login ───────────────────────────────────

LOGIN_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Ccircle cx='32' cy='32' r='30' fill='%230d1117' stroke='%2358a6ff' stroke-width='2'/%3E%3Cpath d='M20 32 L28 32 L32 22 L36 42 L40 30 L44 32' fill='none' stroke='%2358a6ff' stroke-width='2.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
    <title>Login - Link Tracker</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            background: #0d1117; color: #e6edf3;
            min-height: 100vh; display: flex; justify-content: center; align-items: center;
        }
        .login-box {
            background: #161b22; border-radius: 12px; padding: 40px;
            width: 380px; max-width: 90%; border: 1px solid #1a3a2a;
        }
        .login-box h1 { color: #2ecc71; font-size: 1.4rem; margin-bottom: 8px; text-align: center; }
        .login-box p { color: #8b949e; font-size: 0.85rem; text-align: center; margin-bottom: 25px; }
        .form-group { margin-bottom: 15px; }
        .form-group label { display: block; margin-bottom: 5px; color: #8b949e; font-size: 0.8rem; }
        .form-group input {
            width: 100%; padding: 12px; border: 1px solid #30363d;
            border-radius: 6px; background: #0d1117; color: #e6edf3; font-size: 0.9rem;
        }
        .form-group input:focus { outline: none; border-color: #2ecc71; }
        .btn {
            width: 100%; padding: 12px; border: none; border-radius: 6px;
            background: #2ecc71; color: #0d1117; font-size: 0.9rem; font-weight: 700;
            cursor: pointer; transition: all 0.2s; margin-top: 10px;
        }
        .btn:hover { background: #27ae60; }
        .erro { color: #f85149; font-size: 0.8rem; text-align: center; margin-top: 10px; display: none; }
    </style>
</head>
<body>
    <div class="login-box">
        <h1>Link Tracker</h1>
        <p>Acesse o dashboard</p>
        <div class="form-group">
            <label>Usuario</label>
            <input type="text" id="user" placeholder="admin">
        </div>
        <div class="form-group">
            <label>Senha</label>
            <input type="password" id="password" placeholder="Sua senha" onkeydown="if(event.key==='Enter')login()">
        </div>
        <button class="btn" onclick="login()">Entrar</button>
        <div class="erro" id="erro"></div>
    </div>
    <script>
        async function login() {
            const user = document.getElementById('user').value;
            const password = document.getElementById('password').value;
            const resp = await fetch('/api/auth/login', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({user, password})
            });
            const data = await resp.json();
            if (data.ok) {
                window.location.href = '/dashboard';
            } else {
                const el = document.getElementById('erro');
                el.textContent = data.erro || 'Erro ao fazer login';
                el.style.display = 'block';
            }
        }
    </script>
</body>
</html>
"""


# ─── Template HTML do Dashboard ───────────────────────────────

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E%3Ccircle cx='32' cy='32' r='30' fill='%230d1117' stroke='%2358a6ff' stroke-width='2'/%3E%3Cpath d='M20 32 L28 32 L32 22 L36 42 L40 30 L44 32' fill='none' stroke='%2358a6ff' stroke-width='2.5' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
    <title>Link Tracker</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #0d1117; color: #e6edf3; min-height: 100vh; display: flex; }

        /* ── Sidebar ── */
        .sidebar { width: 220px; min-height: 100vh; background: #0b1520; border-right: 1px solid #1a3a2a; position: fixed; top: 0; left: 0; display: flex; flex-direction: column; z-index: 50; }
        .sidebar-logo { padding: 20px 14px; font-size: 1rem; font-weight: 700; color: #2ecc71; border-bottom: 1px solid #1a3a2a; display: flex; align-items: center; gap: 10px; }
        .sidebar-logo svg { width: 20px; height: 20px; flex-shrink: 0; }
        .sidebar-section { padding: 16px 0 4px; }
        .sidebar-section-title { padding: 0 18px; font-size: 0.65rem; font-weight: 600; color: #484f58; text-transform: uppercase; letter-spacing: 1px; margin-bottom: 4px; }
        .sidebar-item { display: flex; align-items: center; gap: 10px; padding: 9px 18px; color: #8b949e; font-size: 0.85rem; cursor: pointer; transition: all 0.15s; border-radius: 6px; margin: 2px 10px; }
        .sidebar-item:hover { color: #e6edf3; background: #1a2332; }
        .sidebar-item.active { color: #fff; background: #2ecc71; border-radius: 6px; }
        .sidebar-item svg { width: 16px; height: 16px; flex-shrink: 0; }
        .sidebar-footer { margin-top: auto; padding: 16px 14px; border-top: 1px solid #1a3a2a; display: flex; flex-direction: column; gap: 8px; }

        /* ── Main ── */
        .main { flex: 1; margin-left: 220px; min-height: 100vh; }
        .page-header { padding: 18px 28px; border-bottom: 1px solid #21262d; display: flex; align-items: center; justify-content: space-between; background: #0d1117; position: sticky; top: 0; z-index: 40; }
        .page-header h1 { font-size: 1.15rem; font-weight: 600; }
        .header-actions { display: flex; gap: 8px; align-items: center; }
        .page-content { padding: 24px 28px; }
        .page { display: none; }
        .page.active { display: block; }

        /* ── Buttons ── */
        .btn { padding: 8px 16px; border: none; border-radius: 6px; cursor: pointer; font-size: 0.82rem; font-weight: 600; transition: all 0.15s; }
        .btn-primary { background: #2ecc71; color: #0d1117; font-weight: 700; }
        .btn-primary:hover { background: #27ae60; }
        .btn-secondary { background: #21262d; color: #e6edf3; }
        .btn-secondary:hover { background: #30363d; }
        .btn-danger { background: #da3633; color: #fff; }
        .btn-danger:hover { background: #f85149; }
        .btn-sm { padding: 5px 10px; font-size: 0.75rem; }
        .btn-ghost { background: transparent; color: #8b949e; border: 1px solid #30363d; }
        .btn-ghost:hover { color: #e6edf3; border-color: #8b949e; }

        /* ── Cards ── */
        .metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin-bottom: 24px; }
        .stat-card { background: #161b22; border: 1px solid #1a3a2a; border-radius: 8px; padding: 16px; }
        .stat-card .value { font-size: 1.6rem; font-weight: 700; font-variant-numeric: tabular-nums; color: #e6edf3; }
        .stat-card .value.blue { color: #2ecc71; }
        .stat-card .value.green { color: #3fb950; }
        .stat-card .value.yellow { color: #d29922; }
        .stat-card .value.red { color: #f85149; }
        .stat-card .label { font-size: 0.75rem; color: #8b949e; margin-top: 4px; text-transform: uppercase; letter-spacing: 0.5px; }

        /* ── Table ── */
        .data-table { width: 100%; border-collapse: collapse; }
        .data-table th { background: #161b22; padding: 10px 12px; text-align: left; color: #8b949e; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid #21262d; font-weight: 600; cursor: pointer; white-space: nowrap; }
        .data-table th:hover { color: #e6edf3; }
        .data-table td { padding: 10px 12px; border-bottom: 1px solid #21262d; font-size: 0.82rem; font-variant-numeric: tabular-nums; }
        .data-table tr:hover { background: #161b22; }
        .data-table tr.expanded { background: #161b22; }
        .slug-link { color: #2ecc71; text-decoration: none; font-weight: 600; }
        .slug-link:hover { text-decoration: underline; }

        /* ── Badges ── */
        .badge { display: inline-block; padding: 2px 8px; border-radius: 12px; font-size: 0.7rem; font-weight: 600; }
        .badge-grupo { background: #21262d; color: #8b949e; }
        .badge-green { background: #23312a; color: #3fb950; }
        .badge-yellow { background: #312d1f; color: #d29922; }
        .badge-red { background: #3d1f20; color: #f85149; }
        .badge-accent { background: #1a3a2a; color: #2ecc71; }

        /* ── Row Expansion ── */
        .row-detail { display: none; background: #0d1117; }
        .row-detail.active { display: table-row; }
        .row-detail td { padding: 16px 20px; }
        .detail-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 16px; }
        .detail-box { background: #161b22; border-radius: 8px; padding: 14px; border: 1px solid #21262d; }
        .detail-box h4 { color: #8b949e; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.5px; margin-bottom: 10px; }
        .detail-row { display: flex; justify-content: space-between; padding: 3px 0; font-size: 0.8rem; }
        .detail-row .name { color: #8b949e; }
        .detail-row .val { color: #e6edf3; font-weight: 600; }

        /* ── Funnel ── */
        .funnel { display: flex; align-items: stretch; gap: 0; margin: 20px 0; background: #161b22; border-radius: 8px; border: 1px solid #21262d; overflow: hidden; }
        .funnel-step { flex: 1; text-align: center; padding: 18px 8px; position: relative; }
        .funnel-step:not(:last-child) { border-right: 1px solid #21262d; }
        .funnel-step .step-value { font-size: 1.4rem; font-weight: 700; color: #e6edf3; }
        .funnel-step .step-label { font-size: 0.72rem; color: #8b949e; margin-top: 3px; }
        .funnel-step .step-rate { font-size: 0.68rem; color: #3fb950; margin-top: 4px; }

        /* ── Filters bar ── */
        .filters-bar { display: flex; gap: 10px; margin-bottom: 16px; align-items: center; flex-wrap: wrap; }
        .filters-bar input, .filters-bar select { padding: 8px 12px; border: 1px solid #30363d; border-radius: 6px; background: #0d1117; color: #e6edf3; font-size: 0.82rem; }
        .filters-bar input:focus, .filters-bar select:focus { outline: none; border-color: #2ecc71; }
        .filters-bar input { flex: 1; min-width: 200px; }

        /* ── Modal ── */
        .modal-overlay { display: none; position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.6); z-index: 100; justify-content: center; align-items: center; }
        .modal-overlay.active { display: flex; }
        .modal { background: #161b22; border-radius: 12px; padding: 28px; width: 520px; max-width: 90%; border: 1px solid #30363d; max-height: 90vh; overflow-y: auto; }
        .modal h2 { color: #e6edf3; font-size: 1.1rem; margin-bottom: 20px; }
        .form-group { margin-bottom: 12px; }
        .form-group label { display: block; margin-bottom: 4px; color: #8b949e; font-size: 0.78rem; }
        .form-group input, .form-group select, .form-group textarea { width: 100%; padding: 9px 12px; border: 1px solid #30363d; border-radius: 6px; background: #0d1117; color: #e6edf3; font-size: 0.85rem; }
        .form-group textarea { min-height: 70px; resize: vertical; font-family: inherit; }
        .form-group input:focus, .form-group textarea:focus, .form-group select:focus { outline: none; border-color: #2ecc71; }
        .form-actions { display: flex; gap: 10px; justify-content: flex-end; margin-top: 18px; }
        .checkbox-group { display: flex; align-items: center; gap: 8px; }
        .checkbox-group input[type="checkbox"] { width: auto; }

        /* ── Insights ── */
        .insights-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; margin-top: 16px; }
        .hour-bar { display: flex; align-items: flex-end; gap: 2px; height: 70px; margin-top: 8px; }
        .hour-col { flex: 1; background: #2ecc71; border-radius: 2px 2px 0 0; min-width: 6px; position: relative; cursor: pointer; transition: background 0.15s; }
        .hour-col:hover { background: #4ade80; }
        .hour-col .tooltip { display: none; position: absolute; bottom: 105%; left: 50%; transform: translateX(-50%); background: #30363d; color: #e6edf3; padding: 3px 8px; border-radius: 4px; font-size: 0.68rem; white-space: nowrap; z-index: 10; }
        .hour-col:hover .tooltip { display: block; }

        /* ── Copy ── */
        .copy-btn { background: none; border: none; color: #8b949e; cursor: pointer; font-size: 0.78rem; padding: 2px 5px; }
        .copy-btn:hover { color: #2ecc71; }
        .copied { color: #3fb950 !important; }

        /* ── Toast ── */
        .toast { position: fixed; bottom: 20px; right: 20px; padding: 12px 20px; background: #161b22; border: 1px solid #21262d; border-radius: 8px; color: #e6edf3; font-size: 0.85rem; z-index: 200; opacity: 0; transform: translateY(10px); transition: all 0.3s; }
        .toast.show { opacity: 1; transform: translateY(0); }
        .toast.success { border-color: #238636; }
        .toast.error { border-color: #da3633; }

        /* ── Scroll distribution ── */
        .scroll-dist { display: flex; gap: 8px; flex-wrap: wrap; }
        .scroll-bucket { flex: 1; min-width: 70px; text-align: center; background: #161b22; border: 1px solid #21262d; border-radius: 6px; padding: 10px 6px; }
        .scroll-bucket .pct { font-size: 1.1rem; font-weight: 700; color: #2ecc71; }
        .scroll-bucket .lbl { font-size: 0.65rem; color: #8b949e; margin-top: 2px; }

        /* ── Vendas table ── */
        .status-approved { color: #3fb950; }
        .status-canceled, .status-refunded { color: #f85149; }
        .status-other { color: #d29922; }

        /* ── Claude Insights ── */
        .quick-questions { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; }
        .quick-questions .btn { font-size: 0.78rem; }
        .insight-response { background: #161b22; border: 1px solid #21262d; border-radius: 8px; padding: 20px; white-space: pre-wrap; font-size: 0.85rem; line-height: 1.6; min-height: 100px; }

        /* ── Bulk modal ── */
        .bulk-tabs { display: flex; gap: 0; margin-bottom: 16px; }
        .bulk-tab { flex: 1; padding: 8px; text-align: center; cursor: pointer; color: #8b949e; font-size: 0.82rem; font-weight: 600; border-bottom: 2px solid #21262d; }
        .bulk-tab.active { color: #2ecc71; border-bottom-color: #2ecc71; }
        .bulk-content { display: none; }
        .bulk-content.active { display: block; }
        .manual-row { display: flex; gap: 8px; margin-bottom: 6px; align-items: center; }
        .manual-row input { padding: 8px 10px; border: 1px solid #30363d; border-radius: 6px; background: #0d1117; color: #e6edf3; font-size: 0.82rem; }
        .manual-row input:focus { outline: none; border-color: #2ecc71; }
        .manual-row input::placeholder { color: #484f58; }

        /* ── Period selector ── */
        .period-selector { display: flex; gap: 4px; background: #21262d; border-radius: 6px; padding: 3px; }
        .period-btn { padding: 5px 12px; border: none; border-radius: 4px; cursor: pointer; font-size: 0.75rem; font-weight: 600; background: transparent; color: #8b949e; transition: all 0.15s; }
        .period-btn.active { background: #2ecc71; color: #0d1117; font-weight: 700; }

        /* ── Context menu ── */
        .ctx-menu {
            display: none; position: fixed; z-index: 200; background: #161b22;
            border: 1px solid #30363d; border-radius: 8px; padding: 6px 0;
            min-width: 200px; box-shadow: 0 8px 24px rgba(0,0,0,0.4);
        }
        .ctx-menu.show { display: block; }
        .ctx-item {
            display: flex; align-items: center; gap: 8px; padding: 8px 14px;
            color: #e6edf3; font-size: 0.82rem; cursor: pointer; transition: background 0.1s;
        }
        .ctx-item:hover { background: #1a3a2a; }
        .ctx-item svg { width: 14px; height: 14px; color: #8b949e; flex-shrink: 0; }
        .ctx-item.danger { color: #f85149; }
        .ctx-item.danger svg { color: #f85149; }
        .ctx-sep { height: 1px; background: #21262d; margin: 4px 0; }
        .ctx-submenu { padding: 4px 14px; max-height: 180px; overflow-y: auto; }
        .ctx-submenu-item {
            display: flex; align-items: center; gap: 6px; padding: 6px 10px;
            color: #8b949e; font-size: 0.78rem; cursor: pointer; border-radius: 4px;
        }
        .ctx-submenu-item:hover { background: #21262d; color: #e6edf3; }
        .ctx-submenu-item svg { width: 14px; height: 14px; flex-shrink: 0; }
        .ctx-label { padding: 4px 14px; font-size: 0.68rem; color: #484f58; text-transform: uppercase; letter-spacing: 0.5px; }

        /* ── Folder tree ── */
        .folder-tree { padding: 0 8px; max-height: 40vh; overflow-y: auto; }
        .folder-tree::-webkit-scrollbar { width: 4px; }
        .folder-tree::-webkit-scrollbar-thumb { background: #30363d; border-radius: 2px; }
        .folder-item {
            display: flex; align-items: center; gap: 6px; padding: 5px 10px;
            color: #8b949e; font-size: 0.78rem; cursor: pointer; border-radius: 4px;
            transition: all 0.15s; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }
        .folder-item:hover { color: #e6edf3; background: #161b22; }
        .folder-item.active { color: #2ecc71; background: #1a3a2a; }
        .folder-item .count { margin-left: auto; font-size: 0.68rem; color: #484f58; min-width: 16px; text-align: right; }
        .folder-item svg { width: 14px; height: 14px; flex-shrink: 0; }
        .folder-all { border-bottom: 1px solid #21262d; margin-bottom: 4px; padding-bottom: 4px; }
        .folder-toggle { font-size: 0.6rem; color: #484f58; cursor: pointer; margin-right: 2px; transition: transform 0.15s; display: inline-block; width: 10px; }
        .folder-toggle.collapsed { transform: rotate(-90deg); }
        .folder-children { overflow: hidden; }
        .folder-children.collapsed { display: none; }

        /* ── Responsive ── */
        @media (max-width: 768px) {
            .sidebar { width: 60px; }
            .sidebar-logo span, .sidebar-section-title, .sidebar-item span { display: none; }
            .sidebar-item { justify-content: center; padding: 12px; }
            .main { margin-left: 60px; }
            .page-content { padding: 16px; }
            .filters-bar { flex-direction: column; }
        }
    </style>
</head>
<body>

<!-- ═══ SIDEBAR ═══ -->
<nav class="sidebar">
    <div class="sidebar-logo">
        <svg viewBox="0 0 24 24" fill="none" stroke="#2ecc71" stroke-width="2" stroke-linecap="round"><path d="M4 12h4l3-9 4 18 3-7h4"/></svg>
        <span>Link Tracker</span>
    </div>

    <div class="sidebar-section">
        <div class="sidebar-section-title">Principal</div>
        <div class="sidebar-item active" onclick="navigateTo('dashboard')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>
            <span>Dashboard</span>
        </div>
        <div class="sidebar-item" onclick="navigateTo('links')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>
            <span>Links</span>
        </div>
    </div>

    <div class="sidebar-section">
        <div class="sidebar-section-title">Analytics</div>
        <div class="sidebar-item" onclick="navigateTo('vendas')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="1" x2="12" y2="23"/><path d="M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6"/></svg>
            <span>Vendas</span>
        </div>
        <div class="sidebar-item" onclick="navigateTo('insights')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>
            <span>Claude Insights</span>
        </div>
        <div class="sidebar-item" onclick="navigateTo('youtube')">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22.54 6.42a2.78 2.78 0 0 0-1.94-2C18.88 4 12 4 12 4s-6.88 0-8.6.46a2.78 2.78 0 0 0-1.94 2A29 29 0 0 0 1 11.75a29 29 0 0 0 .46 5.33A2.78 2.78 0 0 0 3.4 19.13C5.12 19.56 12 19.56 12 19.56s6.88 0 8.6-.46a2.78 2.78 0 0 0 1.94-2 29 29 0 0 0 .46-5.25 29 29 0 0 0-.46-5.43z"/><polygon points="9.75 15.02 15.5 11.75 9.75 8.48 9.75 15.02"/></svg>
            <span>YouTube</span>
        </div>
    </div>

    <div class="sidebar-section">
        <div class="sidebar-section-title">Grupos</div>
        <div class="folder-tree" id="folder-tree"></div>
    </div>

    <div class="sidebar-footer">
        <button class="btn btn-ghost btn-sm" onclick="mostrarTrackerSnippet()">Codigo Tracker</button>
        <button class="btn btn-ghost btn-sm" onclick="syncHotmart()" id="btn-sync">Sync Hotmart</button>
        <button class="btn btn-ghost btn-sm" onclick="logout()" style="color:#f85149;border-color:#f8514933;">Sair</button>
    </div>
</nav>

<!-- ═══ MAIN CONTENT ═══ -->
<div class="main">

    <!-- ── PAGE: Dashboard ── -->
    <div class="page active" id="page-dashboard">
        <div class="page-header">
            <h1>Dashboard</h1>
            <div class="header-actions">
                <select id="dash-grupo" onchange="carregarDashboard()" style="padding:5px 10px;border:1px solid #30363d;border-radius:6px;background:#0d1117;color:#e6edf3;font-size:0.78rem;">
                    <option value="">Todos os grupos</option>
                </select>
                <div class="period-selector" id="dash-period">
                    <button class="period-btn" onclick="setDashPeriod(7)">7d</button>
                    <button class="period-btn active" onclick="setDashPeriod(30)">30d</button>
                    <button class="period-btn" onclick="setDashPeriod(90)">90d</button>
                </div>
            </div>
        </div>
        <div class="page-content">
            <!-- Métricas -->
            <div class="metrics" id="dash-metrics"></div>
            <!-- Funil -->
            <div class="funnel" id="dash-funnel"></div>
            <!-- Grid: Gráfico de dias + Mapa + Dispositivos -->
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:20px;">
                <div class="stat-card">
                    <div style="font-size:0.75rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px;">Cliques por Dia</div>
                    <div id="dash-chart-dias" style="height:120px;display:flex;align-items:flex-end;gap:2px;"></div>
                </div>
                <div class="stat-card">
                    <div style="font-size:0.75rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px;">Cliques por Pais</div>
                    <div id="dash-mapa" style="max-height:200px;overflow-y:auto;"></div>
                </div>
            </div>
            <!-- Grid: Top Links + Horários + Dispositivos -->
            <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:16px;margin-top:16px;">
                <div class="stat-card">
                    <div style="font-size:0.75rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px;">Top Links</div>
                    <div id="dash-top-links"></div>
                </div>
                <div class="stat-card">
                    <div style="font-size:0.75rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px;">Horarios de Pico</div>
                    <div id="dash-horarios"></div>
                </div>
                <div class="stat-card">
                    <div style="font-size:0.75rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px;">Dispositivos</div>
                    <div id="dash-dispositivos"></div>
                </div>
            </div>
            <!-- Top Vídeos -->
            <div style="margin-top:16px;">
                <div class="stat-card">
                    <div style="font-size:0.75rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px;">Top Videos (por cliques)</div>
                    <div id="dash-top-videos"></div>
                </div>
            </div>
        </div>
    </div>

    <!-- ── PAGE: Links ── -->
    <div class="page" id="page-links">
        <div class="page-header">
            <h1>Links</h1>
            <div class="header-actions">
                <div class="period-selector" id="links-period">
                    <button class="period-btn" onclick="setLinksPeriod(7)">7d</button>
                    <button class="period-btn active" onclick="setLinksPeriod(30)">30d</button>
                    <button class="period-btn" onclick="setLinksPeriod(90)">90d</button>
                </div>
                <button class="btn btn-secondary btn-sm" onclick="abrirModalBulk()">Criar em Lote</button>
                <button class="btn btn-primary btn-sm" onclick="abrirModal()">+ Novo Link</button>
            </div>
        </div>
        <div class="page-content">
            <div class="filters-bar">
                <input type="text" placeholder="Buscar slug, titulo ou grupo..." id="links-busca" oninput="carregarLinksEnriched()">
                <select id="links-grupo" onchange="onGrupoFilterChange()" style="min-width:140px;"><option value="">Todos os grupos</option></select>
                <select id="links-ordenar" onchange="carregarLinksEnriched()">
                    <option value="cliques">Mais cliques</option>
                    <option value="vendas">Mais vendas</option>
                    <option value="receita">Mais receita</option>
                    <option value="conversao">Melhor conversao</option>
                    <option value="pageviews">Mais pageviews</option>
                    <option value="criado_em">Mais recentes</option>
                </select>
            </div>
            <div style="overflow-x:auto;">
                <table class="data-table" id="links-table">
                    <thead>
                        <tr>
                            <th>Slug</th>
                            <th>Titulo</th>
                            <th>Grupo</th>
                            <th onclick="sortLinksBy('data_postagem')" style="cursor:pointer;">Data</th>
                            <th onclick="sortLinksBy('cliques')" style="cursor:pointer;">Cliques</th>
                            <th onclick="sortLinksBy('pageviews')" style="cursor:pointer;">PV</th>
                            <th onclick="sortLinksBy('scroll_medio')" style="cursor:pointer;">Scroll</th>
                            <th onclick="sortLinksBy('checkout_clicks')" style="cursor:pointer;">Checkout</th>
                            <th>PV→CK</th>
                            <th onclick="sortLinksBy('vendas')" style="cursor:pointer;">Vendas</th>
                            <th onclick="sortLinksBy('receita')" style="cursor:pointer;">Receita</th>
                            <th onclick="sortLinksBy('conversao')" style="cursor:pointer;">Conv.</th>
                            <th>Acoes</th>
                        </tr>
                    </thead>
                    <tbody id="links-tbody"></tbody>
                </table>
            </div>
        </div>
    </div>

    <!-- ── PAGE: Vendas ── -->
    <div class="page" id="page-vendas">
        <div class="page-header">
            <h1>Vendas</h1>
            <div class="header-actions">
                <button class="btn btn-ghost btn-sm" onclick="toggleVendasCols()" id="btn-vendas-cols">Colunas</button>
            </div>
        </div>
        <div class="page-content">
            <div class="metrics" id="vendas-metrics"></div>
            <!-- Toggle colunas opcionais -->
            <div id="vendas-cols-panel" style="display:none;margin-bottom:12px;padding:10px 14px;background:#161b22;border:1px solid #21262d;border-radius:8px;">
                <span style="font-size:0.72rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.5px;">Colunas opcionais:</span>
                <label style="margin-left:12px;font-size:0.8rem;color:#e6edf3;cursor:pointer;"><input type="checkbox" id="col-nome" onchange="filtrarVendas()" style="margin-right:4px;"> Nome do cliente</label>
                <label style="margin-left:12px;font-size:0.8rem;color:#e6edf3;cursor:pointer;"><input type="checkbox" id="col-email" onchange="filtrarVendas()" style="margin-right:4px;"> Email</label>
                <label style="margin-left:12px;font-size:0.8rem;color:#e6edf3;cursor:pointer;"><input type="checkbox" id="col-motivo" onchange="filtrarVendas()" style="margin-right:4px;"> Motivo cancelamento</label>
            </div>
            <div class="filters-bar">
                <select id="vendas-produto" onchange="filtrarVendas()"><option value="">Todos os produtos</option></select>
                <select id="vendas-status" onchange="filtrarVendas()"><option value="">Todos os status</option></select>
                <select id="vendas-tipo" onchange="filtrarVendas()">
                    <option value="">Todos os tipos</option>
                    <option value="Rastreada">Rastreada</option>
                    <option value="Upsell">Upsell</option>
                    <option value="Organica">Organica</option>
                </select>
                <select id="vendas-campanha" onchange="filtrarVendas()"><option value="">Todas as campanhas</option></select>
                <input type="date" id="vendas-de" onchange="filtrarVendas()">
                <input type="date" id="vendas-ate" onchange="filtrarVendas()">
                <select id="vendas-ordem" onchange="filtrarVendas()">
                    <option value="data_desc">Mais recentes</option>
                    <option value="data_asc">Mais antigos</option>
                    <option value="valor_desc">Maior valor</option>
                    <option value="valor_asc">Menor valor</option>
                </select>
            </div>
            <div style="overflow-x:auto;">
                <table class="data-table" id="vendas-table">
                    <thead id="vendas-thead">
                        <tr>
                            <th>Data</th>
                            <th>Produto</th>
                            <th>Valor</th>
                            <th>Status</th>
                            <th>Pais</th>
                            <th>Video/Campanha</th>
                        </tr>
                    </thead>
                    <tbody id="vendas-tbody"></tbody>
                </table>
            </div>
        </div>
    </div>

    <!-- ── PAGE: Claude Insights ── -->
    <div class="page" id="page-insights">
        <div class="page-header">
            <h1>Claude Insights</h1>
        </div>
        <div class="page-content">
            <div class="quick-questions">
                <button class="btn btn-secondary btn-sm" onclick="perguntarClaude('Qual video converte melhor e por que?')">Melhor video</button>
                <button class="btn btn-secondary btn-sm" onclick="perguntarClaude('Scroll ideal para conversao?')">Scroll ideal</button>
                <button class="btn btn-secondary btn-sm" onclick="perguntarClaude('Gargalos no funil?')">Gargalos</button>
                <button class="btn btn-secondary btn-sm" onclick="perguntarClaude('Analise completa dos dados')">Analise completa</button>
            </div>
            <div style="display:flex;gap:10px;margin-bottom:16px;">
                <input type="text" id="insight-input" placeholder="Faca uma pergunta sobre seus dados..." style="flex:1;padding:10px 14px;border:1px solid #30363d;border-radius:6px;background:#0d1117;color:#e6edf3;font-size:0.85rem;" onkeydown="if(event.key==='Enter')enviarPergunta()">
                <button class="btn btn-primary" onclick="enviarPergunta()">Enviar</button>
            </div>
            <div class="insight-response" id="insight-resp">Faca uma pergunta para comecar...</div>
        </div>
    </div>

    <!-- ── PAGE: YouTube ── -->
    <div class="page" id="page-youtube">
        <div class="page-header">
            <h1>YouTube</h1>
            <div class="header-actions">
                <button class="btn btn-primary btn-sm" onclick="abrirModalCanal()">+ Adicionar Canal</button>
            </div>
        </div>
        <div class="page-content">
            <!-- Canais cadastrados -->
            <div id="yt-canais" style="margin-bottom:24px;"></div>

            <!-- Vídeos do canal selecionado -->
            <div id="yt-videos-section" style="display:none;">
                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
                    <h3 id="yt-videos-title" style="font-size:1rem;font-weight:600;"></h3>
                    <div class="period-selector" id="yt-period">
                        <button class="period-btn" onclick="setYtPeriod(7)">7d</button>
                        <button class="period-btn active" onclick="setYtPeriod(30)">30d</button>
                        <button class="period-btn" onclick="setYtPeriod(90)">90d</button>
                    </div>
                </div>
                <div style="overflow-x:auto;">
                    <table class="data-table">
                        <thead>
                            <tr>
                                <th>Video</th>
                                <th>Publicado</th>
                                <th>Views</th>
                                <th>Likes</th>
                                <th>Link Tracker</th>
                                <th>Cliques</th>
                                <th>Views→CL</th>
                                <th>Checkout</th>
                                <th>PV→CK</th>
                                <th>Vendas</th>
                                <th>Receita</th>
                                <th>Conv.</th>
                            </tr>
                        </thead>
                        <tbody id="yt-videos-tbody"></tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>

</div>

<!-- ═══ MODAL: Adicionar Canal ═══ -->
<div class="modal-overlay" id="modal-canal">
    <div class="modal" style="width:500px;">
        <h2>Adicionar Canal YouTube</h2>
        <div class="form-group">
            <label>ID ou URL do Canal</label>
            <input type="text" id="canal-id" placeholder="UCxxxxxxx ou https://youtube.com/channel/UCxxxxxxx">
        </div>
        <div class="form-group">
            <label>Tag de identificacao</label>
            <input type="text" id="canal-tag" placeholder="ex: DE, EN, ES, PT, Quiz...">
        </div>
        <div class="form-group">
            <label>Slug da pagina (para matching)</label>
            <input type="text" id="canal-slug" placeholder="ex: whispers-from-kaelon, divine-love-frequency">
            <small style="color:#8b949e;font-size:0.7rem;">Parte fixa do slug dos links deste canal. O matching usa "contém".</small>
        </div>
        <div class="form-actions">
            <button class="btn btn-secondary" onclick="document.getElementById('modal-canal').classList.remove('active')">Cancelar</button>
            <button class="btn btn-primary" onclick="adicionarCanal()">Adicionar</button>
        </div>
    </div>
</div>

<!-- ═══ MODAL: Editar Canal ═══ -->
<div class="modal-overlay" id="modal-editar-canal">
    <div class="modal" style="width:500px;">
        <h2 id="editar-canal-title">Editar Canal</h2>
        <input type="hidden" id="editar-canal-id">
        <div class="form-group">
            <label>Tag de identificacao</label>
            <input type="text" id="editar-canal-tag" placeholder="ex: DE, EN, CO1 / CO2">
        </div>
        <div class="form-group">
            <label>Slug da pagina (para matching)</label>
            <input type="text" id="editar-canal-slug" placeholder="ex: whispers-from-kaelon, divine-love-frequency">
            <small style="color:#8b949e;font-size:0.7rem;">Parte fixa do slug dos links deste canal. O matching usa "contém".</small>
        </div>
        <div class="form-actions">
            <button class="btn btn-secondary" onclick="document.getElementById('modal-editar-canal').classList.remove('active')">Cancelar</button>
            <button class="btn btn-primary" onclick="salvarEdicaoCanal()">Salvar</button>
        </div>
    </div>
</div>

<!-- ═══ MODAL: Criar/Editar Link ═══ -->
<div class="modal-overlay" id="modal-link">
    <div class="modal">
        <h2 id="modal-title">Novo Link</h2>
        <input type="hidden" id="edit-id">
        <div class="form-group">
            <label>Slug</label>
            <input type="text" id="link-slug" placeholder="meu-link">
        </div>
        <div class="form-group">
            <label>URL de Destino</label>
            <input type="text" id="link-url" placeholder="https://exemplo.com">
        </div>
        <div class="form-group">
            <label>Titulo (opcional)</label>
            <input type="text" id="link-titulo">
        </div>
        <div style="display:flex;gap:8px;">
            <div class="form-group" style="flex:1;">
                <label>Grupo/Canal (opcional)</label>
                <input type="text" id="link-grupo">
            </div>
            <div class="form-group" style="flex:1;">
                <label>Data de Postagem (opcional)</label>
                <input type="date" id="link-data-postagem">
            </div>
        </div>
        <div class="checkbox-group">
            <input type="checkbox" id="link-repassar" checked>
            <label for="link-repassar" style="margin:0;color:#8b949e;font-size:0.8rem;">Repassar parametros UTM</label>
        </div>
        <div class="form-actions">
            <button class="btn btn-secondary" onclick="fecharModal()">Cancelar</button>
            <button class="btn btn-primary" onclick="salvarLink()">Salvar</button>
        </div>
    </div>
</div>

<!-- ═══ MODAL: Criar em Lote ═══ -->
<div class="modal-overlay" id="modal-bulk">
    <div class="modal" style="width:1270px;max-width:96%;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:18px;">
            <h2 style="margin:0;">Criar Links</h2>
            <div style="display:flex;gap:6px;align-items:center;">
                <select id="bulk-template-select" style="padding:5px 10px;border:1px solid #30363d;border-radius:6px;background:#0d1117;color:#e6edf3;font-size:0.78rem;min-width:140px;">
                    <option value="">Selecionar template...</option>
                </select>
                <button class="btn btn-ghost btn-sm" onclick="carregarTemplateSelecionado()">Carregar</button>
                <button class="btn btn-ghost btn-sm" onclick="salvarComoTemplate()">Salvar</button>
                <button class="btn btn-ghost btn-sm" style="color:#f85149;" onclick="deletarTemplateSelecionado()">Deletar</button>
                <div style="width:1px;height:20px;background:#30363d;margin:0 4px;"></div>
                <button class="btn btn-ghost btn-sm" onclick="fecharModalBulk()" style="font-size:1rem;padding:2px 8px;">✕</button>
            </div>
        </div>

        <!-- Campos globais -->
        <div style="display:flex;gap:10px;margin-bottom:14px;align-items:flex-end;">
            <div class="form-group" style="flex:1;margin:0;">
                <label>Grupo (todos)</label>
                <input type="text" id="bulk-grupo" placeholder="canal-x">
            </div>
            <div class="form-group" style="flex:0.8;margin:0;">
                <label>Data Postagem (todos)</label>
                <input type="date" id="bulk-data-postagem">
            </div>
            <div class="form-group" style="flex:1;margin:0;">
                <label>Sufixo do Slug (diferenciador)</label>
                <input type="text" id="bulk-sufixo" placeholder="ex: 2803" oninput="atualizarPreviewSlugs()">
            </div>
            <div class="form-group" style="flex:1;margin:0;">
                <label>Aplicar a todos UTM Source</label>
                <div style="display:flex;gap:4px;">
                    <input type="text" id="bulk-source-all" placeholder="ex: 2803" style="flex:1;">
                    <button class="btn btn-primary btn-sm" onclick="aplicarSourceTodos()" style="white-space:nowrap;">Aplicar</button>
                </div>
            </div>
        </div>

        <!-- Header das colunas -->
        <div style="display:flex;gap:8px;padding:6px 0;margin-bottom:4px;border-bottom:1px solid #21262d;">
            <div style="flex:2;font-size:0.7rem;color:#8b949e;font-weight:600;text-transform:uppercase;">Slug Base</div>
            <div style="flex:1.2;font-size:0.7rem;color:#8b949e;font-weight:600;text-transform:uppercase;">Slug Final</div>
            <div style="flex:1.5;font-size:0.7rem;color:#8b949e;font-weight:600;text-transform:uppercase;">Titulo</div>
            <div style="flex:3;font-size:0.7rem;color:#8b949e;font-weight:600;text-transform:uppercase;">URL Destino</div>
            <div style="flex:1;font-size:0.7rem;color:#8b949e;font-weight:600;text-transform:uppercase;">UTM Source</div>
            <div style="width:30px;"></div>
        </div>

        <!-- Linhas -->
        <div id="bulk-rows" style="max-height:400px;overflow-y:auto;"></div>
        <button class="btn btn-ghost btn-sm" onclick="addBulkRow()" style="margin-top:8px;">+ Adicionar linha</button>

        <div style="margin-top:12px;padding:8px 12px;background:#0d1117;border:1px solid #1a3a2a;border-radius:6px;font-size:0.72rem;color:#8b949e;">
            <strong style="color:#2ecc71;">Slug final</strong> = slug base + sufixo  |  <strong style="color:#2ecc71;">utm_campaign</strong> = slug final (automatico)
        </div>

        <div class="form-actions">
            <button class="btn btn-secondary" onclick="fecharModalBulk()">Cancelar</button>
            <button class="btn btn-primary" onclick="salvarBulk()">Criar Links</button>
        </div>
    </div>
</div>

<!-- ═══ MODAL: Teste A/B ═══ -->
<div class="modal-overlay" id="modal-ab">
    <div class="modal">
        <h2>Teste A/B</h2>
        <input type="hidden" id="ab-link-id">
        <div class="form-group">
            <label>URL Original (Variante A)</label>
            <input type="text" id="ab-url-a" disabled style="opacity:0.6;">
        </div>
        <div class="form-group">
            <label>URL Variante B</label>
            <input type="text" id="ab-url-b" placeholder="https://variante-b.com">
        </div>
        <div class="form-group">
            <label>Distribuicao A: <span id="ab-ratio-label">50</span>% / B: <span id="ab-ratio-b-label">50</span>%</label>
            <input type="range" id="ab-ratio" min="10" max="90" value="50" oninput="document.getElementById('ab-ratio-label').textContent=this.value;document.getElementById('ab-ratio-b-label').textContent=100-this.value;" style="width:100%;">
        </div>
        <div id="ab-stats" style="display:none;margin:12px 0;padding:12px;background:#0d1117;border-radius:8px;font-size:0.82rem;"></div>
        <div class="form-actions">
            <button class="btn btn-danger btn-sm" id="ab-delete-btn" onclick="deletarAB()" style="display:none;margin-right:auto;">Remover Teste</button>
            <button class="btn btn-secondary" onclick="fecharModalAB()">Cancelar</button>
            <button class="btn btn-primary" onclick="salvarAB()">Salvar</button>
        </div>
    </div>
</div>

<!-- ═══ MODAL: Tracker Snippet ═══ -->
<div class="modal-overlay" id="modal-tracker">
    <div class="modal" style="width:650px;">
        <h2>Codigo do Tracker (Landing Pages)</h2>
        <p style="color:#8b949e;font-size:0.82rem;margin-bottom:14px;">Insira este codigo antes do <code style="background:#21262d;padding:2px 6px;border-radius:3px;">&lt;/body&gt;</code> em todas as suas landing pages para rastrear scroll, tempo e checkout clicks.</p>
        <div style="position:relative;">
            <pre id="tracker-code" style="background:#0d1117;border:1px solid #1a3a2a;border-radius:8px;padding:16px;font-size:0.8rem;color:#2ecc71;overflow-x:auto;white-space:pre-wrap;line-height:1.5;">&lt;script src="https://your-domain.com/static/tracker.js" data-checkout="a[href*='hotmart']"&gt;&lt;/script&gt;</pre>
            <button class="btn btn-primary btn-sm" onclick="copiarTracker()" style="position:absolute;top:10px;right:10px;">Copiar</button>
        </div>
        <div style="margin-top:14px;padding:10px 12px;background:#0d1117;border:1px solid #21262d;border-radius:6px;font-size:0.78rem;color:#8b949e;line-height:1.6;">
            <strong style="color:#e6edf3;">Como funciona:</strong><br>
            - O <strong>utm_campaign</strong> (slug) e passado automaticamente pelo redirect do link<br>
            - O tracker registra: pageview, scroll %, tempo na pagina e clique no checkout<br>
            - Ajuste o <strong>data-checkout</strong> para o seletor do botao de compra da sua LP
        </div>
        <div class="form-actions">
            <button class="btn btn-secondary" onclick="document.getElementById('modal-tracker').classList.remove('active')">Fechar</button>
        </div>
    </div>
</div>

<!-- ═══ CONTEXT MENU ═══ -->
<div class="ctx-menu" id="ctx-menu"></div>

<!-- ═══ TOAST ═══ -->
<div class="toast" id="toast"></div>

<script>
'use strict';

// ─── State ──────────────────────────────────
let dashPeriod = 30;
let linksPeriod = 30;
let allVendas = [];
let currentSort = 'cliques';
let currentSortDir = 'desc';

// ─── Navigation ─────────────────────────────
function navigateTo(page, skipLoad) {
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.querySelectorAll('.sidebar-item').forEach(i => i.classList.remove('active'));
    document.getElementById('page-' + page).classList.add('active');
    // Ativar sidebar item correspondente
    document.querySelectorAll('.sidebar-item').forEach(i => {
        if (i.getAttribute('onclick') && i.getAttribute('onclick').includes("'" + page + "'")) i.classList.add('active');
    });
    saveState('page', page);
    if (skipLoad) return;
    if (page === 'dashboard') carregarDashboard();
    else if (page === 'links') carregarLinksEnriched();
    else if (page === 'vendas') carregarVendas();
    else if (page === 'youtube') carregarCanaisYoutube();
}

// ─── State Persistence (URL hash) ───────────
function saveState(key, val) {
    const params = new URLSearchParams(location.hash.slice(1));
    if (val) params.set(key, val); else params.delete(key);
    location.hash = params.toString();
}
function getState(key) {
    return new URLSearchParams(location.hash.slice(1)).get(key) || '';
}
function restoreState() {
    const page = getState('page') || 'dashboard';
    const grupo = getState('grupo');
    const busca = getState('busca');
    const ordenar = getState('ordenar');
    const lPeriod = getState('lperiod');
    const dPeriod = getState('dperiod');

    // Restaurar período
    if (dPeriod) { dashPeriod = parseInt(dPeriod); document.querySelectorAll('#dash-period .period-btn').forEach(b => { b.classList.remove('active'); if (b.textContent === dPeriod + 'd') b.classList.add('active'); }); }
    if (lPeriod) { linksPeriod = parseInt(lPeriod); document.querySelectorAll('#links-period .period-btn').forEach(b => { b.classList.remove('active'); if (b.textContent === lPeriod + 'd') b.classList.add('active'); }); }

    // Restaurar filtros
    if (busca) document.getElementById('links-busca').value = busca;
    if (ordenar) document.getElementById('links-ordenar').value = ordenar;

    // Navegar para página (sem carregar dados ainda, pois grupo precisa ser populado primeiro)
    navigateTo(page, true);

    // Carregar folder tree
    carregarFolderTree();

    // Carregar dados da página
    if (page === 'links') {
        carregarLinksEnriched().then(() => {
            if (grupo) { document.getElementById('links-grupo').value = grupo; carregarLinksEnriched(); }
        });
    } else if (page === 'dashboard') carregarDashboard();
    else if (page === 'vendas') carregarVendas();
    else if (page === 'youtube') carregarCanaisYoutube();
    else if (page === 'insights') { /* nada a carregar */ }
}

// ─── Toast ──────────────────────────────────
function showToast(msg, type) {
    const t = document.getElementById('toast');
    t.textContent = msg;
    t.className = 'toast ' + (type || '') + ' show';
    setTimeout(() => t.classList.remove('show'), 3000);
}

// ─── Helpers ────────────────────────────────
function pct(a, b) { return b > 0 ? (a / b * 100).toFixed(1) : '0.0'; }
function fmtMoney(v) { return '$' + (v || 0).toFixed(2); }
function fmtDate(d) {
    if (!d) return '-';
    try {
        // Tratar datas YYYY-MM-DD sem converter fuso (evita -1 dia)
        if (/^\d{4}-\d{2}-\d{2}$/.test(d)) {
            const [y, m, day] = d.split('-');
            return day + '/' + m + '/' + y;
        }
        return new Date(d).toLocaleDateString('pt-BR');
    } catch(e) { return d; }
}
function convBadge(v) {
    if (v >= 2) return '<span class="badge badge-green">' + v + '%</span>';
    if (v >= 1) return '<span class="badge badge-yellow">' + v + '%</span>';
    return '<span class="badge badge-red">' + v + '%</span>';
}
function copiar(text, btn) {
    navigator.clipboard.writeText(text);
    btn.classList.add('copied');
    btn.textContent = 'ok';
    setTimeout(() => { btn.classList.remove('copied'); btn.textContent = 'copiar'; }, 1500);
}

// ─── Dashboard ──────────────────────────────
function setDashPeriod(d) {
    dashPeriod = d;
    document.querySelectorAll('#dash-period .period-btn').forEach(b => b.classList.remove('active'));
    event.currentTarget.classList.add('active');
    saveState('dperiod', d);
    carregarDashboard();
}

async function carregarDashboard() {
    const grupo = document.getElementById('dash-grupo').value;
    const params = new URLSearchParams({dias: dashPeriod});
    if (grupo) params.set('grupo', grupo);
    const data = await (await fetch('/api/funil?' + params)).json();

    // Populate grupo filter
    const grupoSelect = document.getElementById('dash-grupo');
    const currentGrupo = grupoSelect.value;
    if (grupoSelect.options.length <= 1) {
        const grupos = await (await fetch('/api/grupos')).json();
        grupos.forEach(g => {
            const opt = document.createElement('option');
            opt.value = g.grupo; opt.textContent = g.grupo;
            if (g.grupo === currentGrupo) opt.selected = true;
            grupoSelect.appendChild(opt);
        });
    }

    // Métricas
    const convTotal = data.cliques > 0 ? (data.vendas / data.cliques * 100).toFixed(2) : '0';
    const epc = data.cliques > 0 ? (data.faturamento / data.cliques).toFixed(2) : '0.00';
    document.getElementById('dash-metrics').innerHTML =
        '<div class="stat-card"><div class="value blue">' + data.cliques + '</div><div class="label">Cliques</div></div>' +
        '<div class="stat-card"><div class="value">' + data.pageviews + '</div><div class="label">Pageviews</div></div>' +
        '<div class="stat-card"><div class="value">' + data.checkout_clicks + '</div><div class="label">Checkout</div></div>' +
        '<div class="stat-card"><div class="value green">' + data.vendas + '</div><div class="label">Vendas</div></div>' +
        '<div class="stat-card"><div class="value green">' + fmtMoney(data.faturamento) + '</div><div class="label">Receita</div></div>' +
        '<div class="stat-card"><div class="value' + (convTotal >= 2 ? ' green' : convTotal >= 1 ? ' yellow' : ' red') + '">' + convTotal + '%</div><div class="label">Conv. Total</div></div>' +
        '<div class="stat-card"><div class="value blue">' + fmtMoney(parseFloat(epc)) + '</div><div class="label">EPC</div></div>';

    // Funil
    const steps = [
        {label: 'Cliques', val: data.cliques},
        {label: 'Pageviews', val: data.pageviews},
        {label: 'Scroll 50%+', val: data.scroll_50},
        {label: 'Checkout', val: data.checkout_clicks},
        {label: 'Vendas', val: data.vendas}
    ];
    let funnelHtml = '';
    steps.forEach((s, i) => {
        const rate = i > 0 && steps[i-1].val > 0 ? pct(s.val, steps[i-1].val) + '%' : '';
        funnelHtml += '<div class="funnel-step"><div class="step-value">' + s.val + '</div><div class="step-label">' + s.label + '</div>' + (rate ? '<div class="step-rate">' + rate + '</div>' : '') + '</div>';
    });
    document.getElementById('dash-funnel').innerHTML = funnelHtml;

    // Gráfico de cliques por dia
    const dias = data.por_dia || [];
    if (dias.length) {
        const maxD = Math.max(...dias.map(d => d.total), 1);
        let chartHtml = '';
        dias.forEach(d => {
            const h = (d.total / maxD * 100).toFixed(0);
            const label = d.dia.substring(5); // MM-DD
            chartHtml += '<div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:2px;">' +
                '<div class="hour-col" style="height:' + Math.max(h, 3) + '%;width:100%;"><div class="tooltip">' + label + ': ' + d.total + '</div></div>' +
                '<span style="font-size:0.55rem;color:#484f58;transform:rotate(-45deg);white-space:nowrap;">' + label + '</span></div>';
        });
        document.getElementById('dash-chart-dias').innerHTML = chartHtml;
    } else {
        document.getElementById('dash-chart-dias').innerHTML = '<div style="color:#484f58;font-size:0.8rem;">Sem dados</div>';
    }

    // Mapa / Países
    const paises = data.por_pais || [];
    if (paises.length) {
        const maxP = paises[0].total;
        let mapaHtml = '';
        paises.forEach(p => {
            const w = (p.total / maxP * 100).toFixed(0);
            mapaHtml += '<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">' +
                '<span style="font-size:0.78rem;color:#8b949e;min-width:100px;">' + p.pais + '</span>' +
                '<div style="flex:1;height:8px;background:#21262d;border-radius:4px;overflow:hidden;">' +
                '<div style="width:' + w + '%;height:100%;background:#2ecc71;border-radius:4px;"></div></div>' +
                '<span style="font-size:0.78rem;font-weight:600;min-width:30px;text-align:right;">' + p.total + '</span></div>';
        });
        document.getElementById('dash-mapa').innerHTML = mapaHtml;
    } else {
        document.getElementById('dash-mapa').innerHTML = '<div style="color:#484f58;font-size:0.8rem;">Sem dados</div>';
    }

    // Top Links
    const topLinks = data.top_links || [];
    let tlHtml = '';
    topLinks.slice(0, 7).forEach((l, i) => {
        tlHtml += '<div class="detail-row"><span class="name" style="font-size:0.78rem;">' + (i+1) + '. /' + l.slug + '</span><span class="val">' + l.cliques + '</span></div>';
    });
    document.getElementById('dash-top-links').innerHTML = tlHtml || '<div style="color:#484f58;font-size:0.8rem;">Sem dados</div>';

    // Horários
    const statsData = await (await fetch('/api/stats')).json();
    let hourHtml = '<div class="hour-bar">';
    const maxH = Math.max(...(statsData.por_hora || []).map(h => h.total), 1);
    for (let h = 0; h < 24; h++) {
        const found = (statsData.por_hora || []).find(x => x.hora === h);
        const val = found ? found.total : 0;
        const pctH = (val / maxH * 100).toFixed(0);
        hourHtml += '<div class="hour-col" style="height:' + Math.max(pctH, 2) + '%"><div class="tooltip">' + h + 'h: ' + val + '</div></div>';
    }
    hourHtml += '</div>';
    document.getElementById('dash-horarios').innerHTML = hourHtml;

    // Dispositivos
    const devs = data.dispositivos || [];
    let devHtml = '';
    devs.forEach(d => {
        const icon = d.dispositivo === 'Mobile' ? '&#128241;' : d.dispositivo === 'Desktop' ? '&#128187;' : '&#128221;';
        devHtml += '<div style="display:flex;align-items:center;gap:8px;margin-bottom:8px;">' +
            '<span style="font-size:1.2rem;">' + icon + '</span>' +
            '<span style="font-size:0.82rem;flex:1;">' + d.dispositivo + '</span>' +
            '<span style="font-size:0.85rem;font-weight:600;">' + d.total + '</span></div>';
    });
    document.getElementById('dash-dispositivos').innerHTML = devHtml || '<div style="color:#484f58;font-size:0.8rem;">Sem dados</div>';

    // Top Vídeos
    const videos = data.por_video || [];
    if (videos.length) {
        let vHtml = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px;">';
        videos.slice(0, 10).forEach(v => {
            const conv = v.cliques > 0 ? (v.vendas / v.cliques * 100).toFixed(1) : '0.0';
            vHtml += '<div style="display:flex;justify-content:space-between;padding:8px 10px;background:#0d1117;border-radius:6px;border:1px solid #21262d;">' +
                '<span style="font-size:0.78rem;color:#2ecc71;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:150px;">' + v.video + '</span>' +
                '<span style="font-size:0.75rem;color:#8b949e;">' + v.cliques + ' cl | ' + v.vendas + ' vd | ' + conv + '%</span></div>';
        });
        vHtml += '</div>';
        document.getElementById('dash-top-videos').innerHTML = vHtml;
    } else {
        document.getElementById('dash-top-videos').innerHTML = '<div style="color:#484f58;font-size:0.8rem;">Sem dados</div>';
    }
}

// ─── Links (Enriched) ──────────────────────
function setLinksPeriod(d) {
    linksPeriod = d;
    document.querySelectorAll('#links-period .period-btn').forEach(b => b.classList.remove('active'));
    event.currentTarget.classList.add('active');
    saveState('lperiod', d);
    carregarLinksEnriched();
}

function sortLinksBy(col) {
    if (currentSort === col) {
        currentSortDir = currentSortDir === 'desc' ? 'asc' : 'desc';
    } else {
        currentSort = col;
        currentSortDir = 'desc';
    }
    document.getElementById('links-ordenar').value = col;
    carregarLinksEnriched();
}

async function carregarLinksEnriched() {
    const busca = document.getElementById('links-busca').value;
    const grupo = document.getElementById('links-grupo').value;
    const ordenar = currentSort || document.getElementById('links-ordenar').value;
    // Salvar filtros no URL
    saveState('grupo', grupo);
    saveState('busca', busca);
    saveState('ordenar', ordenar);
    const params = new URLSearchParams({dias: linksPeriod, ordenar, ordem: currentSortDir});
    if (busca) params.set('busca', busca);
    if (grupo) params.set('grupo', grupo);
    if (activeFolderId) params.set('folder_id', activeFolderId);

    const links = await (await fetch('/api/links/enriched?' + params)).json();

    const tbody = document.getElementById('links-tbody');
    let html = '';
    links.forEach(l => {
        html += '<tr onclick="toggleDetail(' + l.id + ', this)" style="cursor:pointer;">';
        html += '<td><a class="slug-link" href="/' + l.slug + '" target="_blank">/' + l.slug + '</a> <button class="copy-btn" onclick="event.stopPropagation();copiar(location.origin+\\'/'+l.slug+'\\', this)">copiar</button>';
        if (l.ab_id) html += ' <span class="badge badge-blue">A/B</span>';
        html += '</td>';
        html += '<td style="color:#8b949e;font-size:0.8rem;">' + (l.titulo || '-') + '</td>';
        html += '<td>' + (l.grupo ? '<span class="badge badge-grupo">' + l.grupo + '</span>' : '-') + '</td>';
        html += '<td style="color:#8b949e;font-size:0.78rem;">' + (l.data_postagem ? fmtDate(l.data_postagem) : '-') + '</td>';
        html += '<td>' + l.cliques + '</td>';
        html += '<td>' + l.pageviews + '</td>';
        html += '<td>' + Math.round(l.scroll_medio) + '%</td>';
        html += '<td>' + l.checkout_clicks + '</td>';
        const pvCk = l.pageviews > 0 ? (l.checkout_clicks / l.pageviews * 100).toFixed(1) : '0.0';
        html += '<td>' + (pvCk > 0 ? '<span style="color:#d29922;font-size:0.78rem;">' + pvCk + '%</span>' : '<span style="color:#484f58;">-</span>') + '</td>';
        html += '<td style="color:#3fb950;font-weight:600;">' + l.vendas + '</td>';
        html += '<td style="color:#3fb950;font-weight:600;">' + fmtMoney(l.receita) + '</td>';
        html += '<td>' + convBadge(l.conversao) + '</td>';
        html += '<td onclick="event.stopPropagation();">';
        html += '<button class="btn btn-ghost btn-sm" onclick="abrirModalAB(' + l.id + ')" title="A/B">A/B</button> ';
        html += '<button class="btn btn-ghost btn-sm" onclick="editarLink(' + l.id + ')" title="Editar">Edit</button> ';
        html += '<button class="btn btn-sm" style="color:#f85149;" onclick="excluirLink(' + l.id + ',\\'' + l.slug + '\\')" title="Deletar">X</button>';
        html += '</td></tr>';
        html += '<tr class="row-detail" id="detail-' + l.id + '"><td colspan="13"><div class="detail-grid" id="detail-content-' + l.id + '">Carregando...</div></td></tr>';
    });
    tbody.innerHTML = html || '<tr><td colspan="13" style="text-align:center;color:#8b949e;padding:40px;">Nenhum link encontrado</td></tr>';
}

async function toggleDetail(id, row) {
    const detailRow = document.getElementById('detail-' + id);
    if (detailRow.classList.contains('active')) {
        detailRow.classList.remove('active');
        row.classList.remove('expanded');
        return;
    }
    // Close others
    document.querySelectorAll('.row-detail.active').forEach(r => r.classList.remove('active'));
    document.querySelectorAll('tr.expanded').forEach(r => r.classList.remove('expanded'));

    detailRow.classList.add('active');
    row.classList.add('expanded');

    const data = await (await fetch('/api/links/' + id + '/detail?dias=' + linksPeriod)).json();
    const c = document.getElementById('detail-content-' + id);

    let html = '';
    // Paises
    html += '<div class="detail-box"><h4>Paises</h4>';
    (data.paises || []).forEach(p => { html += '<div class="detail-row"><span class="name">' + p.pais + '</span><span class="val">' + p.total + '</span></div>'; });
    if (!data.paises?.length) html += '<div style="color:#484f58;font-size:0.8rem;">Sem dados</div>';
    html += '</div>';

    // Dispositivos
    html += '<div class="detail-box"><h4>Dispositivos</h4>';
    (data.dispositivos || []).forEach(d => { html += '<div class="detail-row"><span class="name">' + d.dispositivo + '</span><span class="val">' + d.total + '</span></div>'; });
    if (!data.dispositivos?.length) html += '<div style="color:#484f58;font-size:0.8rem;">Sem dados</div>';
    html += '</div>';

    // Horarios
    if (data.por_hora && data.por_hora.length) {
        html += '<div class="detail-box"><h4>Horarios</h4><div class="hour-bar">';
        const maxH = Math.max(...data.por_hora.map(h => h.total), 1);
        for (let h = 0; h < 24; h++) {
            const found = data.por_hora.find(x => x.hora === h);
            const val = found ? found.total : 0;
            const pctH = (val / maxH * 100).toFixed(0);
            html += '<div class="hour-col" style="height:' + Math.max(pctH, 2) + '%"><div class="tooltip">' + h + 'h: ' + val + '</div></div>';
        }
        html += '</div></div>';
    }

    // Scroll distribution
    if (data.scroll_25 !== undefined) {
        html += '<div class="detail-box"><h4>Landing Page</h4>';
        html += '<div style="margin-bottom:8px;font-size:0.8rem;color:#8b949e;">Tempo medio: <strong style="color:#e6edf3;">' + Math.round(data.tempo_medio || 0) + 's</strong></div>';
        html += '<div class="scroll-dist">';
        [25,50,75,100].forEach(t => {
            html += '<div class="scroll-bucket"><div class="pct">' + (data['scroll_' + t] || 0) + '</div><div class="lbl">&gt;' + t + '%</div></div>';
        });
        html += '</div></div>';
    }

    // UTM Sources
    if (data.utm_sources && data.utm_sources.length) {
        html += '<div class="detail-box"><h4>UTM Sources</h4>';
        data.utm_sources.forEach(u => { html += '<div class="detail-row"><span class="name">' + u.utm_source + '</span><span class="val">' + u.total + '</span></div>'; });
        html += '</div>';
    }

    // Vendas
    if (data.vendas && data.vendas.total > 0) {
        const v = data.vendas;
        // Resumo
        html += '<div class="detail-box" style="border-color:#1a3a2a;"><h4 style="color:#3fb950;">Vendas (' + v.total + ' - ' + fmtMoney(v.receita) + ')</h4>';

        // Por produto
        if (v.produtos && v.produtos.length) {
            v.produtos.forEach(p => {
                html += '<div class="detail-row"><span class="name">' + p.produto.substring(0, 40) + '</span><span class="val">' + p.total + ' vendas | ' + fmtMoney(p.receita) + '</span></div>';
            });
        }
        html += '</div>';

        // Paises das vendas
        if (v.paises && v.paises.length) {
            html += '<div class="detail-box" style="border-color:#1a3a2a;"><h4 style="color:#3fb950;">Paises (Vendas)</h4>';
            v.paises.forEach(p => { html += '<div class="detail-row"><span class="name">' + p.pais + '</span><span class="val">' + p.total + '</span></div>'; });
            html += '</div>';
        }

        // Horarios das vendas
        if (v.por_hora && v.por_hora.length) {
            html += '<div class="detail-box" style="border-color:#1a3a2a;"><h4 style="color:#3fb950;">Horarios (Vendas)</h4><div class="hour-bar">';
            const maxH = Math.max(...v.por_hora.map(h => h.total), 1);
            for (let h = 0; h < 24; h++) {
                const found = v.por_hora.find(x => x.hora === h);
                const val = found ? found.total : 0;
                const pctH = (val / maxH * 100).toFixed(0);
                html += '<div class="hour-col" style="height:' + Math.max(pctH, 2) + '%;background:#3fb950;"><div class="tooltip">' + h + 'h: ' + val + '</div></div>';
            }
            html += '</div></div>';
        }

        // Vendas recentes
        if (v.recentes && v.recentes.length) {
            html += '<div class="detail-box" style="border-color:#1a3a2a;"><h4 style="color:#3fb950;">Vendas Recentes</h4>';
            v.recentes.forEach(r => {
                html += '<div class="detail-row"><span class="name">' + fmtDate(r.data_venda) + ' - ' + r.produto.substring(0, 30) + '</span><span class="val">' + fmtMoney(r.valor) + ' ' + (r.pais || '') + '</span></div>';
            });
            html += '</div>';
        }
    }

    c.innerHTML = html;
}

// ─── Link CRUD ──────────────────────────────
function abrirModal() {
    document.getElementById('modal-title').textContent = 'Novo Link';
    document.getElementById('edit-id').value = '';
    document.getElementById('link-slug').value = '';
    document.getElementById('link-url').value = '';
    document.getElementById('link-titulo').value = '';
    document.getElementById('link-grupo').value = '';
    document.getElementById('link-data-postagem').value = '';
    document.getElementById('link-repassar').checked = true;
    document.getElementById('modal-link').classList.add('active');
}

function fecharModal() { document.getElementById('modal-link').classList.remove('active'); }

async function editarLink(id) {
    const links = await (await fetch('/api/links')).json();
    const link = links.find(l => l.id === id);
    if (!link) return;
    document.getElementById('modal-title').textContent = 'Editar Link';
    document.getElementById('edit-id').value = id;
    document.getElementById('link-slug').value = link.slug;
    document.getElementById('link-url').value = link.url_destino;
    document.getElementById('link-titulo').value = link.titulo || '';
    document.getElementById('link-grupo').value = link.grupo || '';
    document.getElementById('link-data-postagem').value = link.data_postagem || '';
    document.getElementById('link-repassar').checked = !!link.repassar_params;
    document.getElementById('modal-link').classList.add('active');
}

async function salvarLink() {
    const id = document.getElementById('edit-id').value;
    const body = {
        slug: document.getElementById('link-slug').value,
        url_destino: document.getElementById('link-url').value,
        titulo: document.getElementById('link-titulo').value,
        grupo: document.getElementById('link-grupo').value,
        data_postagem: document.getElementById('link-data-postagem').value,
        repassar_params: document.getElementById('link-repassar').checked ? 1 : 0
    };
    const method = id ? 'PUT' : 'POST';
    const url = id ? '/api/links/' + id : '/api/links';
    const resp = await fetch(url, { method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) });
    const data = await resp.json();
    if (resp.ok) {
        fecharModal();
        showToast(id ? 'Link atualizado!' : 'Link criado!', 'success');
        carregarLinksEnriched();
    } else {
        showToast(data.erro || 'Erro ao salvar', 'error');
    }
}

async function excluirLink(id, slug) {
    if (!confirm('Deletar /' + slug + '?')) return;
    await fetch('/api/links/' + id, { method: 'DELETE' });
    showToast('Link removido', 'success');
    carregarLinksEnriched();
}

// ─── A/B Testing ────────────────────────────
async function abrirModalAB(linkId) {
    document.getElementById('ab-link-id').value = linkId;
    const links = await (await fetch('/api/links')).json();
    const link = links.find(l => l.id === linkId);
    document.getElementById('ab-url-a').value = link ? link.url_destino : '';

    const abResp = await (await fetch('/api/links/' + linkId + '/ab')).json();
    const ab = abResp.ab;
    if (ab) {
        document.getElementById('ab-url-b').value = ab.url_variante_b;
        document.getElementById('ab-ratio').value = ab.ratio_a;
        document.getElementById('ab-ratio-label').textContent = ab.ratio_a;
        document.getElementById('ab-ratio-b-label').textContent = 100 - ab.ratio_a;
        document.getElementById('ab-delete-btn').style.display = 'inline-block';

        const stats = await (await fetch('/api/stats/' + linkId + '/ab')).json();
        document.getElementById('ab-stats').style.display = 'block';
        document.getElementById('ab-stats').innerHTML = 'A: ' + stats.A.total + ' cliques (' + stats.A.hoje + ' hoje) | B: ' + stats.B.total + ' cliques (' + stats.B.hoje + ' hoje)';
    } else {
        document.getElementById('ab-url-b').value = '';
        document.getElementById('ab-ratio').value = 50;
        document.getElementById('ab-ratio-label').textContent = '50';
        document.getElementById('ab-ratio-b-label').textContent = '50';
        document.getElementById('ab-delete-btn').style.display = 'none';
        document.getElementById('ab-stats').style.display = 'none';
    }
    document.getElementById('modal-ab').classList.add('active');
}

function fecharModalAB() { document.getElementById('modal-ab').classList.remove('active'); }

async function salvarAB() {
    const linkId = document.getElementById('ab-link-id').value;
    const body = {
        url_variante_b: document.getElementById('ab-url-b').value,
        ratio_a: parseInt(document.getElementById('ab-ratio').value)
    };
    await fetch('/api/links/' + linkId + '/ab', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) });
    fecharModalAB();
    showToast('Teste A/B salvo!', 'success');
    carregarLinksEnriched();
}

async function deletarAB() {
    const linkId = document.getElementById('ab-link-id').value;
    if (!confirm('Remover teste A/B?')) return;
    await fetch('/api/links/' + linkId + '/ab', { method: 'DELETE' });
    fecharModalAB();
    showToast('Teste A/B removido', 'success');
    carregarLinksEnriched();
}

// ─── Bulk Create ────────────────────────────
let bulkRowCount = 0;

function abrirModalBulk() {
    document.getElementById('modal-bulk').classList.add('active');
    bulkRowCount = 0;
    document.getElementById('bulk-rows').innerHTML = '';
    document.getElementById('bulk-sufixo').value = '';
    document.getElementById('bulk-source-all').value = '';
    document.getElementById('bulk-data-postagem').value = '';
    carregarListaTemplates();
    addBulkRow(); addBulkRow(); addBulkRow();
}
function fecharModalBulk() { document.getElementById('modal-bulk').classList.remove('active'); }

function addBulkRow(slugBase, titulo, url, source) {
    if (bulkRowCount >= 50) return;
    bulkRowCount++;
    const div = document.createElement('div');
    div.className = 'manual-row';
    const sufixo = document.getElementById('bulk-sufixo').value.trim();
    const slugFinal = (slugBase || '') + (sufixo ? '-' + sufixo : '');
    div.innerHTML = `<input type="text" class="br-slug" value="${slugBase||''}" placeholder="slug-base" style="flex:2;" oninput="atualizarPreviewSlugs()">` +
        `<div class="br-preview" style="flex:1.2;font-size:0.78rem;color:#2ecc71;padding:8px 4px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${slugFinal || '-'}</div>` +
        `<input type="text" class="br-titulo" value="${titulo||''}" placeholder="titulo" style="flex:1.5;">` +
        `<input type="text" class="br-url" value="${url||''}" placeholder="https://destino.com" style="flex:3;">` +
        `<input type="text" class="br-source" value="${source||''}" placeholder="2803" style="flex:1;">` +
        `<button class="btn btn-sm" style="color:#f85149;width:30px;flex-shrink:0;" onclick="this.parentElement.remove();bulkRowCount--;">X</button>`;
    document.getElementById('bulk-rows').appendChild(div);
}

function atualizarPreviewSlugs() {
    const sufixo = document.getElementById('bulk-sufixo').value.trim();
    document.querySelectorAll('#bulk-rows .manual-row').forEach(row => {
        const slugBase = row.querySelector('.br-slug').value.trim();
        const preview = row.querySelector('.br-preview');
        preview.textContent = slugBase ? slugBase + (sufixo ? '-' + sufixo : '') : '-';
    });
}

function aplicarSourceTodos() {
    const val = document.getElementById('bulk-source-all').value.trim();
    if (!val) return;
    document.querySelectorAll('#bulk-rows .br-source').forEach(input => { input.value = val; });
    showToast('UTM Source aplicado a todos', 'success');
}

async function carregarListaTemplates() {
    const data = await (await fetch('/api/templates')).json();
    const sel = document.getElementById('bulk-template-select');
    sel.innerHTML = '<option value="">Selecionar template...</option>';
    (data.nomes || []).forEach(n => {
        sel.innerHTML += '<option value="' + n + '">' + n + '</option>';
    });
}

async function salvarComoTemplate() {
    const nome = prompt('Nome do template:');
    if (!nome) return;
    const rows = document.querySelectorAll('#bulk-rows .manual-row');
    const templates = [];
    rows.forEach(r => {
        const slug_base = r.querySelector('.br-slug').value.trim();
        const titulo = r.querySelector('.br-titulo').value.trim();
        const url_destino = r.querySelector('.br-url').value.trim();
        if (slug_base) templates.push({slug_base, titulo, url_destino, grupo: document.getElementById('bulk-grupo').value.trim()});
    });
    if (!templates.length) { showToast('Preencha pelo menos uma linha', 'error'); return; }
    await fetch('/api/templates', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({nome, templates}) });
    showToast('Template "' + nome + '" salvo!', 'success');
    carregarListaTemplates();
    document.getElementById('bulk-template-select').value = nome;
}

async function carregarTemplateSelecionado() {
    const nome = document.getElementById('bulk-template-select').value;
    if (!nome) { showToast('Selecione um template', 'error'); return; }
    const templates = await (await fetch('/api/templates?nome=' + encodeURIComponent(nome))).json();
    if (!templates.length) { showToast('Template vazio', 'error'); return; }
    bulkRowCount = 0;
    document.getElementById('bulk-rows').innerHTML = '';
    templates.forEach(t => addBulkRow(t.slug_base, t.titulo, t.url_destino, ''));
    if (templates[0].grupo) document.getElementById('bulk-grupo').value = templates[0].grupo;
    showToast(templates.length + ' links carregados de "' + nome + '"', 'success');
}

async function deletarTemplateSelecionado() {
    const nome = document.getElementById('bulk-template-select').value;
    if (!nome) { showToast('Selecione um template', 'error'); return; }
    if (!confirm('Deletar template "' + nome + '"?')) return;
    await fetch('/api/templates/' + encodeURIComponent(nome), { method: 'DELETE' });
    showToast('Template deletado', 'success');
    carregarListaTemplates();
}

async function salvarBulk() {
    const rows = document.querySelectorAll('#bulk-rows .manual-row');
    const grupo = document.getElementById('bulk-grupo').value.trim();
    const sufixo = document.getElementById('bulk-sufixo').value.trim();
    const links = [];
    rows.forEach(r => {
        const slugBase = r.querySelector('.br-slug').value.trim();
        const url = r.querySelector('.br-url').value.trim();
        const titulo = r.querySelector('.br-titulo').value.trim();
        if (!slugBase || !url) return;
        const slug = slugBase + (sufixo ? '-' + sufixo : '');
        links.push({slug, url_destino: url, titulo, data_postagem: document.getElementById('bulk-data-postagem').value});
    });
    if (!links.length) { showToast('Preencha pelo menos um link', 'error'); return; }
    const body = { modo: 'manual', links, grupo };
    const resp = await fetch('/api/links/bulk', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) });
    const data = await resp.json();
    if (data.ok) {
        if (data.erros && data.erros.length) {
            const errSet = new Set(data.erros);
            document.querySelectorAll('#bulk-rows .manual-row').forEach(row => {
                const slugBase = row.querySelector('.br-slug').value.trim();
                const finalSlug = slugBase + (sufixo ? '-' + sufixo : '');
                if (errSet.has(finalSlug.toLowerCase().replace(/\\s+/g, '-'))) {
                    row.style.border = '2px solid #f85149';
                } else {
                    row.querySelector('.br-preview').style.color = '#3fb950';
                    row.querySelector('.br-preview').textContent += ' ok';
                }
            });
            showToast(data.criados + ' criados, ' + data.erros.length + ' duplicados', 'error');
            carregarLinksEnriched();
        } else {
            showToast(data.criados + ' links criados!', 'success');
            fecharModalBulk();
            carregarLinksEnriched();
        }
    } else {
        showToast(data.erro || 'Erro', 'error');
    }
}

// ─── Vendas ─────────────────────────────────
function toggleVendasCols() {
    const panel = document.getElementById('vendas-cols-panel');
    panel.style.display = panel.style.display === 'none' ? 'block' : 'none';
}

async function carregarVendas() {
    const data = await (await fetch('/api/vendas')).json();
    allVendas = data.recentes || [];

    const m = document.getElementById('vendas-metrics');
    const ticketMedio = data.total_vendas > 0 ? (data.faturamento / data.total_vendas) : 0;
    m.innerHTML =
        '<div class="stat-card"><div class="value green">' + data.total_vendas + '</div><div class="label">Vendas (30d)</div></div>' +
        '<div class="stat-card"><div class="value green">' + fmtMoney(data.faturamento) + '</div><div class="label">Receita (30d)</div></div>' +
        '<div class="stat-card"><div class="value">' + data.vendas_hoje + '</div><div class="label">Vendas Hoje</div></div>' +
        '<div class="stat-card"><div class="value">' + fmtMoney(data.faturamento_hoje) + '</div><div class="label">Receita Hoje</div></div>' +
        '<div class="stat-card"><div class="value blue">' + fmtMoney(ticketMedio) + '</div><div class="label">Ticket Medio</div></div>';

    // Populate filters
    const produtos = [...new Set(allVendas.map(v => v.produto).filter(Boolean))];
    document.getElementById('vendas-produto').innerHTML = '<option value="">Todos os produtos</option>' + produtos.map(p => '<option>' + p + '</option>').join('');

    const statuses = [...new Set(allVendas.map(v => v.status).filter(Boolean))];
    document.getElementById('vendas-status').innerHTML = '<option value="">Todos os status</option>' + statuses.map(s => '<option' + (s === 'APPROVED' ? ' selected' : '') + '>' + s + '</option>').join('');

    const campanhas = [...new Set(allVendas.map(v => v.utm_source || v.utm_campaign).filter(Boolean))];
    document.getElementById('vendas-campanha').innerHTML = '<option value="">Todas as campanhas</option>' + campanhas.map(c => '<option>' + c + '</option>').join('');

    filtrarVendas();
}

function filtrarVendas() {
    let vendas = [...allVendas];
    const produto = document.getElementById('vendas-produto').value;
    const status = document.getElementById('vendas-status').value;
    const tipo = document.getElementById('vendas-tipo').value;
    const campanha = document.getElementById('vendas-campanha').value;
    const de = document.getElementById('vendas-de').value;
    const ate = document.getElementById('vendas-ate').value;
    const ordem = document.getElementById('vendas-ordem').value;

    if (produto) vendas = vendas.filter(v => v.produto === produto);
    if (status) vendas = vendas.filter(v => v.status === status);
    if (tipo) vendas = vendas.filter(v => classificarTipoVenda(v, allVendas).tipo === tipo);
    if (campanha) vendas = vendas.filter(v => (v.utm_source || v.utm_campaign) === campanha);
    if (de) vendas = vendas.filter(v => v.data_venda >= de);
    if (ate) vendas = vendas.filter(v => v.data_venda <= ate + 'T23:59:59');

    if (ordem === 'data_desc') vendas.sort((a, b) => (b.data_venda || '').localeCompare(a.data_venda || ''));
    else if (ordem === 'data_asc') vendas.sort((a, b) => (a.data_venda || '').localeCompare(b.data_venda || ''));
    else if (ordem === 'valor_desc') vendas.sort((a, b) => (b.valor || 0) - (a.valor || 0));
    else if (ordem === 'valor_asc') vendas.sort((a, b) => (a.valor || 0) - (b.valor || 0));

    renderizarVendas(vendas);
}

function classificarTipoVenda(venda, todasVendas) {
    const src = venda.utm_source || venda.utm_campaign || '';
    // Se tem src (slug), é SEMPRE rastreada
    if (src) return {tipo: 'Rastreada', cor: '#3fb950', bg: '#23312a'};
    // Sem src: verificar se é upsell (mesmo email comprou outro produto em <60min)
    if (venda.comprador_email) {
        const dv = new Date(venda.data_venda).getTime();
        const isUpsell = todasVendas.some(other => {
            if (other.transaction_id === venda.transaction_id) return false;
            if (other.comprador_email !== venda.comprador_email) return false;
            if (other.produto === venda.produto) return false;
            const do2 = new Date(other.data_venda).getTime();
            return Math.abs(dv - do2) < 60 * 60 * 1000; // 60 min
        });
        if (isUpsell) return {tipo: 'Upsell', cor: '#d29922', bg: '#312d1f'};
    }
    return {tipo: 'Organica', cor: '#8b949e', bg: '#21262d'};
}

function renderizarVendas(vendas) {
    const showNome = document.getElementById('col-nome').checked;
    const showEmail = document.getElementById('col-email').checked;
    const showMotivo = document.getElementById('col-motivo').checked;

    // Rebuild header
    let thHtml = '<tr><th>Data</th><th>Produto</th><th>Valor</th><th>Status</th><th>Tipo</th><th>Pais</th><th>Video/Campanha</th>';
    if (showNome) thHtml += '<th>Cliente</th>';
    if (showEmail) thHtml += '<th>Email</th>';
    if (showMotivo) thHtml += '<th>Motivo</th>';
    thHtml += '</tr>';
    document.getElementById('vendas-thead').innerHTML = thHtml;

    const totalCols = 7 + (showNome ? 1 : 0) + (showEmail ? 1 : 0) + (showMotivo ? 1 : 0);

    let html = '';
    vendas.forEach(v => {
        const statusClass = ['APPROVED','COMPLETE'].includes(v.status) ? 'status-approved' : ['CANCELED','REFUNDED'].includes(v.status) ? 'status-canceled' : 'status-other';
        const tipo = classificarTipoVenda(v, allVendas);
        html += '<tr>';
        html += '<td>' + fmtDate(v.data_venda) + '</td>';
        html += '<td style="max-width:250px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + (v.produto || '-') + '</td>';
        html += '<td style="font-weight:600;">' + fmtMoney(v.valor) + '</td>';
        html += '<td class="' + statusClass + '">' + (v.status || '-') + '</td>';
        html += '<td><span class="badge" style="background:' + tipo.bg + ';color:' + tipo.cor + ';">' + tipo.tipo + '</span></td>';
        html += '<td>' + (v.pais || '-') + '</td>';
        html += '<td>' + (v.utm_source || v.utm_campaign || '-') + '</td>';
        if (showNome) html += '<td style="font-size:0.78rem;color:#8b949e;">' + (v.comprador_nome || '-') + '</td>';
        if (showEmail) html += '<td style="font-size:0.78rem;color:#8b949e;">' + (v.comprador_email || '-') + '</td>';
        if (showMotivo) html += '<td style="font-size:0.78rem;color:#f85149;">' + (['CANCELED','REFUNDED'].includes(v.status) ? (v.status === 'REFUNDED' ? 'Reembolso' : 'Cancelado') : '-') + '</td>';
        html += '</tr>';
    });
    document.getElementById('vendas-tbody').innerHTML = html || '<tr><td colspan="' + totalCols + '" style="text-align:center;color:#8b949e;padding:30px;">Nenhuma venda encontrada</td></tr>';
}

// ─── Claude Insights ────────────────────────
function perguntarClaude(q) {
    document.getElementById('insight-input').value = q;
    enviarPergunta();
}

async function enviarPergunta() {
    const pergunta = document.getElementById('insight-input').value.trim();
    if (!pergunta) return;
    const resp_el = document.getElementById('insight-resp');
    resp_el.textContent = 'Analisando...';
    try {
        const resp = await fetch('/api/insights', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({pergunta, dias: 30}) });
        const data = await resp.json();
        resp_el.textContent = data.ok ? data.resposta : (data.erro || 'Erro');
    } catch(e) {
        resp_el.textContent = 'Erro ao conectar';
    }
}

// ─── Folder Tree ────────────────────────────
let allPastas = [];
let allGruposSoltos = [];
let activeFolderId = null;

async function carregarFolderTree() {
    const data = await (await fetch('/api/pastas')).json();
    allPastas = data.pastas || [];
    allGruposSoltos = data.grupos_soltos || [];
    const tree = document.getElementById('folder-tree');
    const activeGrupo = getState('grupo') || '';
    const activeFolder = getState('folder') || '';
    activeFolderId = activeFolder ? parseInt(activeFolder) : null;

    let html = '';
    // "Todos"
    html += '<div class="folder-item folder-all' + (!activeGrupo && !activeFolder ? ' active' : '') + '" onclick="selecionarTodos()" ondragover="event.preventDefault()" ondrop="dropOnRoot(event)">';
    html += '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>';
    html += '<span>Todos</span></div>';

    // Pastas com grupos dentro
    html += renderFolderLevel(allPastas, null, 0, activeFolder, activeGrupo);

    // Grupos soltos (sem pasta)
    if (allGruposSoltos.length) {
        html += '<div style="border-top:1px solid #21262d;margin:6px 0;padding-top:4px;">';
        html += '<div style="font-size:0.6rem;color:#484f58;padding:2px 10px;text-transform:uppercase;letter-spacing:0.5px;">Sem pasta</div>';
        allGruposSoltos.forEach(g => {
            html += renderGrupoItem(g, activeGrupo);
        });
        html += '</div>';
    }

    // Criar pasta
    html += '<div class="folder-item" onclick="criarPastaPrompt(null)" style="color:#2ecc71;margin-top:6px;">';
    html += '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>';
    html += '<span>Nova Pasta</span></div>';

    tree.innerHTML = html;

    // Atualizar dropdown de grupo nos filtros
    atualizarDropdownGrupos();
}

function isFolderCollapsed(id) { return localStorage.getItem('fc_' + id) === '1'; }
function toggleFolder(id, e) {
    e.stopPropagation();
    const collapsed = !isFolderCollapsed(id);
    localStorage.setItem('fc_' + id, collapsed ? '1' : '0');
    const children = document.getElementById('fc-' + id);
    const toggle = document.getElementById('ft-' + id);
    if (children) children.classList.toggle('collapsed', collapsed);
    if (toggle) toggle.classList.toggle('collapsed', collapsed);
}

function renderFolderLevel(pastas, parentId, depth, activeFolder, activeGrupo) {
    let html = '';
    const children = pastas.filter(p => p.parent_id === parentId);
    children.forEach(p => {
        const isActive = String(p.id) === activeFolder;
        const indent = depth * 14;
        const esc = p.nome.replace(/'/g, "\\\\'");
        const hasChildren = (p.grupos && p.grupos.length) || pastas.some(x => x.parent_id === p.id);
        const collapsed = isFolderCollapsed(p.id);
        // Pasta header
        html += '<div class="folder-item' + (isActive ? ' active' : '') + '" style="padding-left:' + (10 + indent) + 'px;" onclick="selecionarPasta(' + p.id + ')" oncontextmenu="event.preventDefault();menuPasta(event,' + p.id + ',\\'' + esc + '\\')" ondragover="event.preventDefault();this.style.background=\\'#1a3a2a\\'" ondragleave="this.style.background=\\'\\'" ondrop="dropOnFolder(event,' + p.id + ')">';
        if (hasChildren) html += '<span class="folder-toggle' + (collapsed ? ' collapsed' : '') + '" id="ft-' + p.id + '" onclick="toggleFolder(' + p.id + ',event)">&#9660;</span>';
        html += '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>';
        html += '<span>' + p.nome + '</span>';
        if (p.total_links) html += '<span class="count">' + p.total_links + '</span>';
        html += '</div>';
        // Children container (collapsible)
        html += '<div class="folder-children' + (collapsed ? ' collapsed' : '') + '" id="fc-' + p.id + '">';
        if (p.grupos && p.grupos.length) {
            p.grupos.forEach(g => {
                html += '<div style="padding-left:' + (24 + indent) + 'px;">' + renderGrupoItem(g, activeGrupo) + '</div>';
            });
        }
        html += renderFolderLevel(pastas, p.id, depth + 1, activeFolder, activeGrupo);
        html += '</div>';
    });
    return html;
}

function renderGrupoItem(g, activeGrupo) {
    const esc = g.grupo.replace(/'/g, "\\\\'");
    const isActive = g.grupo === activeGrupo;
    return '<div class="folder-item' + (isActive ? ' active' : '') + '" draggable="true" ondragstart="event.dataTransfer.setData(\\'grupo\\',' + '\\'' + esc + '\\')" onclick="selecionarGrupo(\\'' + esc + '\\')" oncontextmenu="event.preventDefault();menuGrupo(event,\\'' + esc + '\\')">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="1"/></svg>' +
        '<span>' + g.grupo + '</span>' +
        '<span class="count">' + g.total + '</span></div>';
}

function atualizarDropdownGrupos() {
    const sel = document.getElementById('links-grupo');
    const current = sel.value;
    const todosGrupos = [];
    // Pegar grupos de dentro das pastas + soltos
    allPastas.forEach(p => { if (p.grupos) p.grupos.forEach(g => todosGrupos.push(g.grupo)); });
    allGruposSoltos.forEach(g => todosGrupos.push(g.grupo));
    const unicos = [...new Set(todosGrupos)].sort();
    sel.innerHTML = '<option value="">Todos os grupos</option>' + unicos.map(g => '<option value="' + g + '"' + (g === current ? ' selected' : '') + '>' + g + '</option>').join('');
}

function onGrupoFilterChange() {
    const grupo = document.getElementById('links-grupo').value;
    saveState('grupo', grupo);
    carregarLinksEnriched();
}

// Drag & drop
function dropOnFolder(e, folderId) {
    e.preventDefault();
    e.currentTarget.style.background = '';
    const grupo = e.dataTransfer.getData('grupo');
    if (grupo) moverGrupoParaPastaId(folderId, grupo);
}
function dropOnRoot(e) {
    e.preventDefault();
    const grupo = e.dataTransfer.getData('grupo');
    if (grupo) moverGrupoParaPastaId(0, grupo);
}

function selecionarTodos() {
    document.querySelectorAll('.folder-item').forEach(f => f.classList.remove('active'));
    event.currentTarget.classList.add('active');
    document.getElementById('links-grupo').value = '';
    activeFolderId = null;
    saveState('grupo', '');
    saveState('folder', '');
    navigateTo('links');
}

function selecionarGrupo(grupo) {
    document.querySelectorAll('.folder-item').forEach(f => f.classList.remove('active'));
    event.currentTarget.classList.add('active');
    document.getElementById('links-grupo').value = grupo;
    activeFolderId = null;
    saveState('grupo', grupo);
    saveState('folder', '');
    navigateTo('links');
}

function selecionarPasta(folderId) {
    document.querySelectorAll('.folder-item').forEach(f => f.classList.remove('active'));
    event.currentTarget.classList.add('active');
    document.getElementById('links-grupo').value = '';
    activeFolderId = folderId;
    saveState('folder', folderId);
    saveState('grupo', '');
    navigateTo('links');
}

async function criarPastaPrompt(parentId) {
    hideCtxMenu();
    const nome = prompt('Nome da pasta:');
    if (!nome) return;
    await fetch('/api/pastas', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({nome, parent_id: parentId}) });
    showToast('Pasta criada!', 'success');
    carregarFolderTree();
}

// ─── Context Menu ────────────────────────────
function showCtxMenu(e, html) {
    const menu = document.getElementById('ctx-menu');
    menu.innerHTML = html;
    menu.classList.add('show');
    // Posicionar
    let x = e.clientX, y = e.clientY;
    menu.style.left = x + 'px';
    menu.style.top = y + 'px';
    // Ajustar se sair da tela
    requestAnimationFrame(() => {
        const rect = menu.getBoundingClientRect();
        if (rect.right > window.innerWidth) menu.style.left = (x - rect.width) + 'px';
        if (rect.bottom > window.innerHeight) menu.style.top = (y - rect.height) + 'px';
    });
}
function hideCtxMenu() { document.getElementById('ctx-menu').classList.remove('show'); }
document.addEventListener('click', hideCtxMenu);

function menuPasta(e, folderId, nome) {
    e.preventDefault(); e.stopPropagation();
    const todosGrupos = [...allGruposSoltos];
    allPastas.forEach(p => { if (p.grupos) p.grupos.forEach(g => todosGrupos.push(g)); });
    let gruposHtml = todosGrupos.map(g =>
        '<div class="ctx-submenu-item" onclick="moverGrupoParaPastaId(' + folderId + ',\\'' + g.grupo.replace(/'/g, "\\\\'") + '\\')">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="1"/></svg>' +
        g.grupo + ' <span style="color:#484f58;margin-left:auto;">' + g.total + '</span></div>'
    ).join('');

    showCtxMenu(e,
        '<div class="ctx-item" onclick="criarPastaPrompt(' + folderId + ')">' +
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/><line x1="12" y1="11" x2="12" y2="17"/><line x1="9" y1="14" x2="15" y2="14"/></svg>' +
            'Criar subpasta</div>' +
        '<div class="ctx-item" onclick="renomearPastaInline(' + folderId + ',\\'' + nome.replace(/'/g, "\\\\'") + '\\')">' +
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z"/></svg>' +
            'Renomear</div>' +
        '<div class="ctx-sep"></div>' +
        '<div class="ctx-label">Mover grupo para ca</div>' +
        '<div class="ctx-submenu">' + (gruposHtml || '<div style="color:#484f58;font-size:0.78rem;padding:4px;">Nenhum grupo</div>') + '</div>' +
        '<div class="ctx-sep"></div>' +
        '<div class="ctx-item danger" onclick="deletarPastaConfirm(' + folderId + ',\\'' + nome.replace(/'/g, "\\\\'") + '\\')">' +
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>' +
            'Deletar pasta</div>'
    );
}

function menuGrupo(e, grupo) {
    e.preventDefault(); e.stopPropagation();
    const esc = grupo.replace(/'/g, "\\\\'");
    let pastasHtml = allPastas.map(p =>
        '<div class="ctx-submenu-item" onclick="moverGrupoParaPastaId(' + p.id + ',\\'' + esc + '\\')">' +
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z"/></svg>' +
        p.nome + '</div>'
    ).join('');

    showCtxMenu(e,
        '<div class="ctx-label">Mover "' + grupo + '" para</div>' +
        '<div class="ctx-submenu">' +
            (pastasHtml || '<div style="color:#484f58;font-size:0.78rem;padding:4px;">Crie uma pasta primeiro</div>') +
        '</div>' +
        '<div class="ctx-sep"></div>' +
        '<div class="ctx-item" onclick="moverGrupoParaPastaId(0,\\'' + esc + '\\')">' +
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 6L6 18M6 6l12 12"/></svg>' +
            'Remover da pasta</div>'
    );
}

async function renomearPastaInline(folderId, nomeAtual) {
    hideCtxMenu();
    const nome = prompt('Novo nome:', nomeAtual);
    if (!nome || nome === nomeAtual) return;
    await fetch('/api/pastas/' + folderId, { method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({nome}) });
    showToast('Pasta renomeada!', 'success');
    carregarFolderTree();
}

async function deletarPastaConfirm(folderId, nome) {
    hideCtxMenu();
    if (!confirm('Deletar pasta "' + nome + '"?')) return;
    await fetch('/api/pastas/' + folderId, { method: 'DELETE' });
    showToast('Pasta deletada', 'success');
    carregarFolderTree();
}

async function moverGrupoParaPastaId(folderId, grupo) {
    hideCtxMenu();
    await fetch('/api/pastas/' + folderId + '/mover', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({grupo}) });
    showToast('Grupo "' + grupo + '" movido!', 'success');
    carregarFolderTree();
    carregarLinksEnriched();
}

// ─── YouTube ────────────────────────────────
let ytPeriod = 30;
let ytActiveChannel = null;

function setYtPeriod(d) {
    ytPeriod = d;
    document.querySelectorAll('#yt-period .period-btn').forEach(b => b.classList.remove('active'));
    event.currentTarget.classList.add('active');
    if (ytActiveChannel) carregarVideosCanal(ytActiveChannel.channel_id, ytActiveChannel.nome);
}

function abrirModalCanal() {
    document.getElementById('canal-id').value = '';
    document.getElementById('canal-tag').value = '';
    document.getElementById('canal-slug').value = '';
    document.getElementById('modal-canal').classList.add('active');
}

async function adicionarCanal() {
    const channel_id = document.getElementById('canal-id').value.trim();
    const tag = document.getElementById('canal-tag').value.trim();
    const slug_pagina = document.getElementById('canal-slug').value.trim();
    if (!channel_id) { showToast('Informe o ID ou URL do canal', 'error'); return; }
    const resp = await fetch('/api/youtube/canais', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({channel_id, tag, slug_pagina}) });
    const data = await resp.json();
    if (resp.ok) {
        document.getElementById('modal-canal').classList.remove('active');
        showToast('Canal "' + data.canal.nome + '" adicionado!', 'success');
        carregarCanaisYoutube();
    } else {
        showToast(data.erro || 'Erro', 'error');
    }
}

function abrirEditarCanal(channelId, nome, tag, slugPagina) {
    document.getElementById('editar-canal-id').value = channelId;
    document.getElementById('editar-canal-title').textContent = 'Editar - ' + nome;
    document.getElementById('editar-canal-tag').value = tag || '';
    document.getElementById('editar-canal-slug').value = slugPagina || '';
    document.getElementById('modal-editar-canal').classList.add('active');
}

async function salvarEdicaoCanal() {
    const channel_id = document.getElementById('editar-canal-id').value;
    const tag = document.getElementById('editar-canal-tag').value.trim();
    const slug_pagina = document.getElementById('editar-canal-slug').value.trim();
    const resp = await fetch('/api/youtube/canais/' + channel_id, { method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({tag, slug_pagina}) });
    if (resp.ok) {
        document.getElementById('modal-editar-canal').classList.remove('active');
        showToast('Canal atualizado!', 'success');
        carregarCanaisYoutube();
    } else {
        showToast('Erro ao salvar', 'error');
    }
}

async function removerCanal(channelId, nome) {
    if (!confirm('Remover canal "' + nome + '"?')) return;
    await fetch('/api/youtube/canais/' + channelId, { method: 'DELETE' });
    showToast('Canal removido', 'success');
    carregarCanaisYoutube();
    document.getElementById('yt-videos-section').style.display = 'none';
}

async function carregarCanaisYoutube() {
    const canais = await (await fetch('/api/youtube/canais')).json();
    const container = document.getElementById('yt-canais');
    if (!canais.length) {
        container.innerHTML = '<div style="text-align:center;color:#484f58;padding:40px;">Nenhum canal cadastrado. Clique em "+ Adicionar Canal" para comecar.</div>';
        return;
    }
    let html = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:12px;">';
    canais.forEach(c => {
        const nomeEsc = c.nome.replace(/'/g, "\\\\'");
        const tagEsc = (c.tag || '').replace(/'/g, "\\\\'");
        const slugEsc = (c.slug_pagina || '').replace(/'/g, "\\\\'");
        html += '<div class="stat-card" style="cursor:pointer;display:flex;gap:12px;align-items:center;position:relative;" onclick="carregarVideosCanal(\\'' + c.channel_id + '\\',\\'' + nomeEsc + '\\')">';
        html += '<img src="' + (c.thumb || '') + '" style="width:40px;height:40px;border-radius:50%;" onerror="this.style.display=\\'none\\'">';
        html += '<div style="flex:1;overflow:hidden;">';
        html += '<div style="font-weight:600;font-size:0.85rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + c.nome + '</div>';
        html += '<div style="font-size:0.72rem;color:#8b949e;display:flex;gap:4px;align-items:center;flex-wrap:wrap;">';
        if (c.tag) html += '<span class="badge badge-accent" style="margin-right:2px;">' + c.tag + '</span>';
        if (c.slug_pagina) html += '<span style="padding:1px 6px;border-radius:8px;background:rgba(59,130,246,0.15);color:#3b82f6;font-size:0.65rem;font-weight:600;">/' + c.slug_pagina + '</span> ';
        html += c.inscritos.toLocaleString() + ' inscritos | ' + c.total_videos + ' videos</div>';
        html += '</div>';
        html += '<div style="position:absolute;top:6px;right:6px;display:flex;gap:4px;">';
        html += '<button class="btn btn-sm" style="color:#3b82f6;font-size:0.75rem;padding:2px 6px;background:rgba(59,130,246,0.1);border-radius:4px;" onclick="event.stopPropagation();abrirEditarCanal(\\'' + c.channel_id + '\\',\\'' + nomeEsc + '\\',\\'' + tagEsc + '\\',\\'' + slugEsc + '\\')">Editar</button>';
        html += '<button class="btn btn-sm" style="color:#f85149;font-size:0.7rem;" onclick="event.stopPropagation();removerCanal(\\'' + c.channel_id + '\\',\\'' + nomeEsc + '\\')">X</button>';
        html += '</div>';
        html += '</div>';
    });
    html += '</div>';
    container.innerHTML = html;
}

async function carregarVideosCanal(channelId, nome) {
    ytActiveChannel = {channel_id: channelId, nome: nome, slug_pagina: ''};
    document.getElementById('yt-videos-section').style.display = 'block';
    document.getElementById('yt-videos-title').textContent = 'Videos - ' + nome;
    const tbody = document.getElementById('yt-videos-tbody');
    tbody.innerHTML = '<tr><td colspan="12" style="text-align:center;color:#8b949e;padding:20px;">Carregando videos...</td></tr>';

    // Buscar canal pra pegar tags e slug_pagina
    const canais = await (await fetch('/api/youtube/canais')).json();
    const canal = canais.find(c => c.channel_id === channelId);
    const tags = canal && canal.tag ? canal.tag.split('/').map(t => t.trim().toUpperCase()) : [];
    const slugPagina = (canal && canal.slug_pagina) ? canal.slug_pagina.toLowerCase() : '';

    const videos = await (await fetch('/api/youtube/videos/' + channelId + '?dias=' + ytPeriod + '&max_results=50')).json();
    const allLinks = await (await fetch('/api/links/enriched?dias=' + ytPeriod + '&ordenar=cliques&ordem=desc')).json();

    // Filtrar links pelo slug da pagina do canal (matching aproximado)
    const linksData = slugPagina ? allLinks.filter(l => l.slug && l.slug.toLowerCase().includes(slugPagina)) : allLinks;

    // Agrupar vídeos por data pra saber a ordem (1º, 2º do dia)
    const videosPorData = {};
    videos.forEach(v => {
        if (!videosPorData[v.publicado_em]) videosPorData[v.publicado_em] = [];
        videosPorData[v.publicado_em].push(v);
    });
    // Ordenar cada grupo por hora (mais antigo primeiro = 1º do dia)
    Object.values(videosPorData).forEach(arr => arr.sort((a, b) => a.video_id.localeCompare(b.video_id)));

    let html = '';
    videos.forEach(v => {
        const pubDate = v.publicado_em;
        // Descobrir posição do vídeo no dia (0 = primeiro, 1 = segundo)
        const videosNoDia = videosPorData[pubDate] || [];
        const posicao = videosNoDia.indexOf(v);
        // Tag correspondente à posição
        const tagDoVideo = tags[posicao] || tags[0] || '';

        // Buscar link: título do link matches tag + mesma data
        let matchingLink = null;
        if (tagDoVideo) {
            matchingLink = linksData.find(l => {
                if (!l.data_postagem || l.data_postagem !== pubDate) return false;
                if (!l.titulo) return false;
                const t = l.titulo.toUpperCase();
                // Match exato, ou tag contém titulo, ou titulo contém tag
                return t === tagDoVideo || tagDoVideo.startsWith(t) || t.startsWith(tagDoVideo);
            });
        }
        // Fallback: só por data se não achou por tag
        if (!matchingLink) {
            matchingLink = linksData.find(l => l.data_postagem === pubDate && !l.titulo);
        }

        const ml = matchingLink;
        const cliques = ml ? ml.cliques : 0;
        const pv = ml ? ml.pageviews : 0;
        const checkout = ml ? ml.checkout_clicks : 0;
        const vendas = ml ? ml.vendas : 0;
        const receita = ml ? ml.receita : 0;
        const viewsCl = v.views > 0 && cliques > 0 ? (cliques / v.views * 100).toFixed(2) : '-';
        const pvCk = pv > 0 && checkout > 0 ? (checkout / pv * 100).toFixed(1) : '-';
        const conv = cliques > 0 && vendas > 0 ? (vendas / cliques * 100).toFixed(2) : '-';

        html += '<tr>';
        html += '<td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">';
        html += '<a href="https://youtube.com/watch?v=' + v.video_id + '" target="_blank" class="slug-link" style="font-weight:400;">' + v.titulo.substring(0, 55) + '</a></td>';
        html += '<td style="color:#8b949e;font-size:0.78rem;">' + fmtDate(v.publicado_em) + '</td>';
        html += '<td style="font-weight:600;">' + v.views.toLocaleString() + '</td>';
        html += '<td>' + v.likes.toLocaleString() + '</td>';
        html += '<td>' + (ml ? '<span class="badge badge-accent">/' + ml.slug + '</span>' : '<span style="color:#484f58;">-</span>') + '</td>';
        html += '<td>' + (cliques || '-') + '</td>';
        html += '<td>' + (viewsCl !== '-' ? '<span style="color:#d29922;">' + viewsCl + '%</span>' : '-') + '</td>';
        html += '<td>' + (checkout || '-') + '</td>';
        html += '<td>' + (pvCk !== '-' ? '<span style="color:#d29922;">' + pvCk + '%</span>' : '-') + '</td>';
        html += '<td style="color:#3fb950;font-weight:600;">' + (vendas || '-') + '</td>';
        html += '<td style="color:#3fb950;font-weight:600;">' + (receita > 0 ? fmtMoney(receita) : '-') + '</td>';
        html += '<td>' + (conv !== '-' ? convBadge(parseFloat(conv)) : '-') + '</td>';
        html += '</tr>';
    });
    tbody.innerHTML = html || '<tr><td colspan="12" style="text-align:center;color:#8b949e;padding:20px;">Nenhum video encontrado</td></tr>';
}

// ─── Tracker Snippet ────────────────────────
function mostrarTrackerSnippet() {
    document.getElementById('modal-tracker').classList.add('active');
}
function copiarTracker() {
    const code = '<script src="https://your-domain.com/static/tracker.js" data-checkout="a[href*=\\'hotmart\\']"><\\/script>';
    navigator.clipboard.writeText(code);
    showToast('Codigo copiado!', 'success');
}

// ─── Hotmart Sync ───────────────────────────
async function syncHotmart() {
    const btn = document.getElementById('btn-sync');
    btn.textContent = 'Sincronizando...';
    btn.disabled = true;
    try {
        const resp = await fetch('/api/hotmart/sync', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}' });
        const data = await resp.json();
        showToast(data.ok ? data.sincronizadas + ' vendas sincronizadas' : (data.erro || 'Erro'), data.ok ? 'success' : 'error');
    } catch(e) {
        showToast('Erro de conexao', 'error');
    }
    btn.textContent = 'Sync Hotmart';
    btn.disabled = false;
}

// ─── Logout ─────────────────────────────────
async function logout() {
    await fetch('/api/auth/logout', { method: 'POST' });
    window.location.href = '/login';
}

// ─── Init ───────────────────────────────────
restoreState();
setInterval(() => { if (getState('page') === 'dashboard' || !getState('page')) carregarDashboard(); }, 60000);


</script>

</body>
</html>
"""
