import sqlite3
import os
from datetime import datetime

DADOS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados")
os.makedirs(DADOS_DIR, exist_ok=True)
DB_PATH = os.path.join(DADOS_DIR, "links.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT UNIQUE NOT NULL,
            url_destino TEXT NOT NULL,
            titulo TEXT DEFAULT '',
            grupo TEXT DEFAULT '',
            repassar_params INTEGER DEFAULT 1,
            ativo INTEGER DEFAULT 1,
            criado_em TEXT DEFAULT (datetime('now')),
            atualizado_em TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS cliques (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link_id INTEGER NOT NULL,
            data_hora TEXT DEFAULT (datetime('now')),
            pais TEXT DEFAULT '',
            cidade TEXT DEFAULT '',
            dispositivo TEXT DEFAULT '',
            navegador TEXT DEFAULT '',
            referrer TEXT DEFAULT '',
            utm_source TEXT DEFAULT '',
            utm_medium TEXT DEFAULT '',
            utm_campaign TEXT DEFAULT '',
            utm_content TEXT DEFAULT '',
            FOREIGN KEY (link_id) REFERENCES links(id)
        );

        CREATE TABLE IF NOT EXISTS pageviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            link_id INTEGER,
            url_pagina TEXT DEFAULT '',
            scroll_max INTEGER DEFAULT 0,
            tempo_segundos INTEGER DEFAULT 0,
            checkout_clicado INTEGER DEFAULT 0,
            utm_source TEXT DEFAULT '',
            utm_medium TEXT DEFAULT '',
            utm_campaign TEXT DEFAULT '',
            utm_content TEXT DEFAULT '',
            dispositivo TEXT DEFAULT '',
            data_hora TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (link_id) REFERENCES links(id)
        );

        CREATE TABLE IF NOT EXISTS vendas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id TEXT UNIQUE NOT NULL,
            produto TEXT NOT NULL,
            valor REAL DEFAULT 0,
            moeda TEXT DEFAULT 'USD',
            status TEXT DEFAULT '',
            comprador_email TEXT DEFAULT '',
            comprador_nome TEXT DEFAULT '',
            pais TEXT DEFAULT '',
            data_venda TEXT DEFAULT '',
            utm_source TEXT DEFAULT '',
            utm_campaign TEXT DEFAULT '',
            data_registro TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS ab_tests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            link_id INTEGER NOT NULL UNIQUE,
            url_variante_b TEXT NOT NULL,
            ratio_a INTEGER DEFAULT 50,
            ativo INTEGER DEFAULT 1,
            criado_em TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (link_id) REFERENCES links(id)
        );

        CREATE INDEX IF NOT EXISTS idx_links_slug ON links(slug);
        CREATE INDEX IF NOT EXISTS idx_cliques_link_id ON cliques(link_id);
        CREATE INDEX IF NOT EXISTS idx_cliques_data ON cliques(data_hora);
        CREATE INDEX IF NOT EXISTS idx_pageviews_session ON pageviews(session_id);
        CREATE INDEX IF NOT EXISTS idx_pageviews_link ON pageviews(link_id);
        CREATE INDEX IF NOT EXISTS idx_pageviews_data ON pageviews(data_hora);
        CREATE INDEX IF NOT EXISTS idx_vendas_transaction ON vendas(transaction_id);
        CREATE INDEX IF NOT EXISTS idx_vendas_data ON vendas(data_venda);
        CREATE INDEX IF NOT EXISTS idx_ab_tests_link ON ab_tests(link_id);

        CREATE TABLE IF NOT EXISTS folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            parent_id INTEGER DEFAULT NULL,
            ordem INTEGER DEFAULT 0,
            FOREIGN KEY (parent_id) REFERENCES folders(id)
        );

        CREATE INDEX IF NOT EXISTS idx_folders_parent ON folders(parent_id);

        CREATE TABLE IF NOT EXISTS product_groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            produtos TEXT DEFAULT '',
            criado_em TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS link_groups (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            padrao TEXT DEFAULT '',
            slugs_extras TEXT DEFAULT '',
            slugs_excluidos TEXT DEFAULT '',
            criado_em TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS canais_youtube (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id TEXT UNIQUE NOT NULL,
            nome TEXT DEFAULT '',
            tag TEXT DEFAULT '',
            slug_pagina TEXT DEFAULT '',
            thumb TEXT DEFAULT '',
            inscritos INTEGER DEFAULT 0,
            total_videos INTEGER DEFAULT 0,
            criado_em TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS link_templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            template_name TEXT DEFAULT 'Padrao',
            slug_base TEXT NOT NULL,
            titulo TEXT DEFAULT '',
            url_destino TEXT NOT NULL,
            grupo TEXT DEFAULT '',
            ordem INTEGER DEFAULT 0
        );
    """)

    # Migrações
    for migration in [
        "ALTER TABLE cliques ADD COLUMN variante TEXT DEFAULT ''",
        "ALTER TABLE links ADD COLUMN folder_id INTEGER DEFAULT NULL",
        "ALTER TABLE links ADD COLUMN data_postagem TEXT DEFAULT ''",
        "ALTER TABLE link_templates ADD COLUMN template_name TEXT DEFAULT 'Padrao'",
        "ALTER TABLE canais_youtube ADD COLUMN slug_pagina TEXT DEFAULT ''",
    ]:
        try:
            conn.execute(migration)
            conn.commit()
        except sqlite3.OperationalError:
            pass

    conn.close()


# ─── Links ────────────────────────────────────────────────────

def criar_link(slug, url_destino, titulo="", grupo="", repassar_params=1, data_postagem=""):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO links (slug, url_destino, titulo, grupo, repassar_params, data_postagem) VALUES (?, ?, ?, ?, ?, ?)",
            (slug, url_destino, titulo, grupo, repassar_params, data_postagem)
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False
    finally:
        conn.close()


def buscar_link_por_slug(slug):
    conn = get_db()
    row = conn.execute("SELECT * FROM links WHERE slug = ? AND ativo = 1", (slug,)).fetchone()
    conn.close()
    return dict(row) if row else None


def listar_links():
    conn = get_db()
    rows = conn.execute("""
        SELECT l.*, COUNT(c.id) as total_cliques
        FROM links l
        LEFT JOIN cliques c ON c.link_id = l.id
        WHERE l.ativo = 1
        GROUP BY l.id
        ORDER BY l.criado_em DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def atualizar_link(link_id, slug=None, url_destino=None, titulo=None, grupo=None, repassar_params=None, data_postagem=None):
    conn = get_db()
    campos = []
    valores = []
    if slug is not None:
        campos.append("slug = ?")
        valores.append(slug)
    if url_destino is not None:
        campos.append("url_destino = ?")
        valores.append(url_destino)
    if titulo is not None:
        campos.append("titulo = ?")
        valores.append(titulo)
    if grupo is not None:
        campos.append("grupo = ?")
        valores.append(grupo)
    if repassar_params is not None:
        campos.append("repassar_params = ?")
        valores.append(repassar_params)
    if data_postagem is not None:
        campos.append("data_postagem = ?")
        valores.append(data_postagem)
    if campos:
        campos.append("atualizado_em = datetime('now')")
        valores.append(link_id)
        conn.execute(f"UPDATE links SET {', '.join(campos)} WHERE id = ?", valores)
        conn.commit()
    conn.close()


def deletar_link(link_id):
    conn = get_db()
    conn.execute("UPDATE links SET ativo = 0 WHERE id = ?", (link_id,))
    conn.commit()
    conn.close()


# ─── Cliques ──────────────────────────────────────────────────

def registrar_clique(link_id, pais="", cidade="", dispositivo="", navegador="", referrer="",
                     utm_source="", utm_medium="", utm_campaign="", utm_content="", variante=""):
    conn = get_db()
    conn.execute(
        """INSERT INTO cliques (link_id, pais, cidade, dispositivo, navegador, referrer,
           utm_source, utm_medium, utm_campaign, utm_content, variante)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (link_id, pais, cidade, dispositivo, navegador, referrer,
         utm_source, utm_medium, utm_campaign, utm_content, variante)
    )
    conn.commit()
    conn.close()


def obter_cliques_link(link_id, dias=30):
    conn = get_db()
    rows = conn.execute("""
        SELECT * FROM cliques
        WHERE link_id = ? AND data_hora >= datetime('now', ?)
        ORDER BY data_hora DESC
    """, (link_id, f"-{dias} days")).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def obter_stats_link(link_id):
    conn = get_db()
    stats = {}

    # Total
    stats["total"] = conn.execute(
        "SELECT COUNT(*) FROM cliques WHERE link_id = ?", (link_id,)
    ).fetchone()[0]

    # Hoje
    stats["hoje"] = conn.execute(
        "SELECT COUNT(*) FROM cliques WHERE link_id = ? AND date(data_hora) = date('now')",
        (link_id,)
    ).fetchone()[0]

    # Últimos 7 dias
    stats["semana"] = conn.execute(
        "SELECT COUNT(*) FROM cliques WHERE link_id = ? AND data_hora >= datetime('now', '-7 days')",
        (link_id,)
    ).fetchone()[0]

    # Por país
    rows = conn.execute("""
        SELECT pais, COUNT(*) as total FROM cliques
        WHERE link_id = ? AND pais != '' GROUP BY pais ORDER BY total DESC LIMIT 10
    """, (link_id,)).fetchall()
    stats["paises"] = [dict(r) for r in rows]

    # Por dispositivo
    rows = conn.execute("""
        SELECT dispositivo, COUNT(*) as total FROM cliques
        WHERE link_id = ? AND dispositivo != '' GROUP BY dispositivo ORDER BY total DESC
    """, (link_id,)).fetchall()
    stats["dispositivos"] = [dict(r) for r in rows]

    # Por dia (últimos 30 dias)
    rows = conn.execute("""
        SELECT date(data_hora) as dia, COUNT(*) as total FROM cliques
        WHERE link_id = ? AND data_hora >= datetime('now', '-30 days')
        GROUP BY dia ORDER BY dia
    """, (link_id,)).fetchall()
    stats["por_dia"] = [dict(r) for r in rows]

    # Por hora (horários de pico)
    rows = conn.execute("""
        SELECT CAST(strftime('%H', data_hora) AS INTEGER) as hora, COUNT(*) as total
        FROM cliques WHERE link_id = ?
        GROUP BY hora ORDER BY hora
    """, (link_id,)).fetchall()
    stats["por_hora"] = [dict(r) for r in rows]

    # Por UTM source
    rows = conn.execute("""
        SELECT utm_source, COUNT(*) as total FROM cliques
        WHERE link_id = ? AND utm_source != ''
        GROUP BY utm_source ORDER BY total DESC LIMIT 10
    """, (link_id,)).fetchall()
    stats["utm_sources"] = [dict(r) for r in rows]

    # Por UTM campaign
    rows = conn.execute("""
        SELECT utm_campaign, COUNT(*) as total FROM cliques
        WHERE link_id = ? AND utm_campaign != ''
        GROUP BY utm_campaign ORDER BY total DESC LIMIT 10
    """, (link_id,)).fetchall()
    stats["utm_campaigns"] = [dict(r) for r in rows]

    conn.close()
    return stats


def obter_stats_geral():
    conn = get_db()
    stats = {}

    stats["total_links"] = conn.execute(
        "SELECT COUNT(*) FROM links WHERE ativo = 1"
    ).fetchone()[0]

    stats["total_cliques"] = conn.execute(
        "SELECT COUNT(*) FROM cliques"
    ).fetchone()[0]

    stats["cliques_hoje"] = conn.execute(
        "SELECT COUNT(*) FROM cliques WHERE date(data_hora) = date('now')"
    ).fetchone()[0]

    stats["cliques_semana"] = conn.execute(
        "SELECT COUNT(*) FROM cliques WHERE data_hora >= datetime('now', '-7 days')"
    ).fetchone()[0]

    # Top 10 links
    rows = conn.execute("""
        SELECT l.slug, l.titulo, l.url_destino, COUNT(c.id) as total
        FROM links l
        LEFT JOIN cliques c ON c.link_id = l.id
        WHERE l.ativo = 1
        GROUP BY l.id
        ORDER BY total DESC
        LIMIT 10
    """).fetchall()
    stats["top_links"] = [dict(r) for r in rows]

    # Cliques por dia (últimos 30 dias)
    rows = conn.execute("""
        SELECT date(data_hora) as dia, COUNT(*) as total FROM cliques
        WHERE data_hora >= datetime('now', '-30 days')
        GROUP BY dia ORDER BY dia
    """).fetchall()
    stats["por_dia"] = [dict(r) for r in rows]

    # Horários de pico (geral)
    rows = conn.execute("""
        SELECT CAST(strftime('%H', data_hora) AS INTEGER) as hora, COUNT(*) as total
        FROM cliques GROUP BY hora ORDER BY hora
    """).fetchall()
    stats["por_hora"] = [dict(r) for r in rows]

    # Por grupo
    rows = conn.execute("""
        SELECT l.grupo, COUNT(c.id) as total
        FROM links l
        LEFT JOIN cliques c ON c.link_id = l.id
        WHERE l.ativo = 1 AND l.grupo != ''
        GROUP BY l.grupo ORDER BY total DESC
    """).fetchall()
    stats["por_grupo"] = [dict(r) for r in rows]

    # Top UTM sources (geral)
    rows = conn.execute("""
        SELECT utm_source, COUNT(*) as total FROM cliques
        WHERE utm_source != ''
        GROUP BY utm_source ORDER BY total DESC LIMIT 10
    """).fetchall()
    stats["utm_sources"] = [dict(r) for r in rows]

    conn.close()
    return stats


# ─── Pageviews ───────────────────────────────────────────────

def registrar_pageview(session_id, link_id=None, url_pagina="", dispositivo="",
                       utm_source="", utm_medium="", utm_campaign="", utm_content=""):
    conn = get_db()
    conn.execute(
        """INSERT INTO pageviews (session_id, link_id, url_pagina, dispositivo,
           utm_source, utm_medium, utm_campaign, utm_content)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (session_id, link_id, url_pagina, dispositivo,
         utm_source, utm_medium, utm_campaign, utm_content)
    )
    conn.commit()
    pv_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return pv_id


def atualizar_pageview(session_id, scroll_max=None, tempo_segundos=None, checkout_clicado=None):
    conn = get_db()
    campos = []
    valores = []
    if scroll_max is not None:
        campos.append("scroll_max = MAX(scroll_max, ?)")
        valores.append(scroll_max)
    if tempo_segundos is not None:
        campos.append("tempo_segundos = ?")
        valores.append(tempo_segundos)
    if checkout_clicado is not None:
        campos.append("checkout_clicado = 1")
    if campos:
        valores.append(session_id)
        conn.execute(f"UPDATE pageviews SET {', '.join(campos)} WHERE session_id = ?", valores)
        conn.commit()
    conn.close()


def obter_stats_pageviews(link_id=None, dias=30):
    conn = get_db()
    stats = {}
    where = "WHERE data_hora >= datetime('now', ?)"
    params = [f"-{dias} days"]
    if link_id:
        where += " AND link_id = ?"
        params.append(link_id)

    stats["total_pageviews"] = conn.execute(
        f"SELECT COUNT(*) FROM pageviews {where}", params
    ).fetchone()[0]

    stats["scroll_medio"] = conn.execute(
        f"SELECT COALESCE(AVG(scroll_max), 0) FROM pageviews {where}", params
    ).fetchone()[0]

    stats["tempo_medio"] = conn.execute(
        f"SELECT COALESCE(AVG(tempo_segundos), 0) FROM pageviews {where} AND tempo_segundos > 0", params
    ).fetchone()[0]

    stats["checkout_clicks"] = conn.execute(
        f"SELECT COUNT(*) FROM pageviews {where} AND checkout_clicado = 1", params
    ).fetchone()[0]

    # Distribuição de scroll
    for threshold in [25, 50, 75, 100]:
        count = conn.execute(
            f"SELECT COUNT(*) FROM pageviews {where} AND scroll_max >= ?", params + [threshold]
        ).fetchone()[0]
        stats[f"scroll_{threshold}"] = count

    # Scroll por UTM campaign (por vídeo)
    rows = conn.execute(f"""
        SELECT utm_campaign, COUNT(*) as total,
               AVG(scroll_max) as scroll_medio,
               AVG(CASE WHEN tempo_segundos > 0 THEN tempo_segundos END) as tempo_medio,
               SUM(checkout_clicado) as checkouts
        FROM pageviews {where} AND utm_campaign != ''
        GROUP BY utm_campaign ORDER BY total DESC LIMIT 20
    """, params).fetchall()
    stats["por_video"] = [dict(r) for r in rows]

    conn.close()
    return stats


# ─── Vendas ──────────────────────────────────────────────────

def registrar_venda(transaction_id, produto, valor, moeda="USD", status="",
                    comprador_email="", comprador_nome="", pais="",
                    data_venda="", utm_source="", utm_campaign=""):
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO vendas (transaction_id, produto, valor, moeda, status,
               comprador_email, comprador_nome, pais, data_venda, utm_source, utm_campaign)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (transaction_id, produto, valor, moeda, status,
             comprador_email, comprador_nome, pais, data_venda, utm_source, utm_campaign)
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        conn.execute(
            """UPDATE vendas SET status = ?, valor = ?, data_venda = ?
               WHERE transaction_id = ?""",
            (status, valor, data_venda, transaction_id)
        )
        conn.commit()
        return False
    finally:
        conn.close()


def obter_stats_vendas(dias=30):
    conn = get_db()
    stats = {}
    where_dias = f"AND data_venda >= datetime('now', '-{dias} days')"

    stats["total_vendas"] = conn.execute(
        f"SELECT COUNT(*) FROM vendas WHERE status IN ('APPROVED','COMPLETE') {where_dias}"
    ).fetchone()[0]

    stats["faturamento"] = conn.execute(
        f"SELECT COALESCE(SUM(valor), 0) FROM vendas WHERE status IN ('APPROVED','COMPLETE') {where_dias}"
    ).fetchone()[0]

    stats["vendas_hoje"] = conn.execute(
        "SELECT COUNT(*) FROM vendas WHERE status IN ('APPROVED','COMPLETE') AND date(data_venda) = date('now')"
    ).fetchone()[0]

    stats["faturamento_hoje"] = conn.execute(
        "SELECT COALESCE(SUM(valor), 0) FROM vendas WHERE status IN ('APPROVED','COMPLETE') AND date(data_venda) = date('now')"
    ).fetchone()[0]

    rows = conn.execute(f"""
        SELECT produto, COUNT(*) as total, SUM(valor) as faturamento
        FROM vendas WHERE status IN ('APPROVED','COMPLETE') {where_dias}
        GROUP BY produto ORDER BY faturamento DESC
    """).fetchall()
    stats["por_produto"] = [dict(r) for r in rows]

    rows = conn.execute(f"""
        SELECT pais, COUNT(*) as total, SUM(valor) as faturamento
        FROM vendas WHERE status IN ('APPROVED','COMPLETE') AND pais != '' {where_dias}
        GROUP BY pais ORDER BY faturamento DESC LIMIT 10
    """).fetchall()
    stats["por_pais"] = [dict(r) for r in rows]

    rows = conn.execute(f"""
        SELECT date(data_venda) as dia, COUNT(*) as total, SUM(valor) as faturamento
        FROM vendas WHERE status IN ('APPROVED','COMPLETE') {where_dias}
        GROUP BY dia ORDER BY dia
    """).fetchall()
    stats["por_dia"] = [dict(r) for r in rows]

    rows = conn.execute("""
        SELECT * FROM vendas ORDER BY data_venda DESC
    """).fetchall()
    stats["recentes"] = [dict(r) for r in rows]

    conn.close()
    return stats


# ─── Funil (cruzamento de dados) ─────────────────────────────

def obter_stats_funil(dias=30, utm_campaign=None):
    conn = get_db()
    where_dias = f"AND data_hora >= datetime('now', '-{dias} days')"
    where_dias_vendas = f"AND data_venda >= datetime('now', '-{dias} days')"
    params = []
    extra = ""
    extra_vendas = ""

    if utm_campaign:
        extra = " AND utm_campaign = ?"
        extra_vendas = " AND utm_campaign = ?"
        params = [utm_campaign]

    funil = {}
    funil["cliques"] = conn.execute(
        f"SELECT COUNT(*) FROM cliques WHERE 1=1 {where_dias}{extra}", params
    ).fetchone()[0]

    funil["pageviews"] = conn.execute(
        f"SELECT COUNT(*) FROM pageviews WHERE 1=1 {where_dias}{extra}", params
    ).fetchone()[0]

    funil["scroll_50"] = conn.execute(
        f"SELECT COUNT(*) FROM pageviews WHERE scroll_max >= 50 {where_dias}{extra}", params
    ).fetchone()[0]

    funil["checkout_clicks"] = conn.execute(
        f"SELECT COUNT(*) FROM pageviews WHERE checkout_clicado = 1 {where_dias}{extra}", params
    ).fetchone()[0]

    funil["vendas"] = conn.execute(
        f"SELECT COUNT(*) FROM vendas WHERE status IN ('APPROVED','COMPLETE') {where_dias_vendas}{extra_vendas}", params
    ).fetchone()[0]

    funil["faturamento"] = conn.execute(
        f"SELECT COALESCE(SUM(valor), 0) FROM vendas WHERE status IN ('APPROVED','COMPLETE') {where_dias_vendas}{extra_vendas}", params
    ).fetchone()[0]

    rows = conn.execute(f"""
        SELECT utm_campaign, COUNT(*) as cliques
        FROM cliques WHERE utm_campaign != '' {where_dias}
        GROUP BY utm_campaign ORDER BY cliques DESC LIMIT 20
    """).fetchall()

    videos = []
    for r in rows:
        camp = r["utm_campaign"]
        pv = conn.execute(
            f"SELECT COUNT(*) as total, AVG(scroll_max) as scroll_medio, SUM(checkout_clicado) as checkouts FROM pageviews WHERE utm_campaign = ? {where_dias}",
            (camp,)
        ).fetchone()
        v = conn.execute(
            f"SELECT COUNT(*) as total, COALESCE(SUM(valor), 0) as faturamento FROM vendas WHERE utm_campaign = ? AND status IN ('APPROVED','COMPLETE') {where_dias_vendas}",
            (camp,)
        ).fetchone()
        videos.append({
            "video": camp,
            "cliques": r["cliques"],
            "pageviews": pv["total"] if pv else 0,
            "scroll_medio": round(pv["scroll_medio"] or 0) if pv else 0,
            "checkout_clicks": pv["checkouts"] or 0 if pv else 0,
            "vendas": v["total"] if v else 0,
            "faturamento": v["faturamento"] if v else 0,
        })
    funil["por_video"] = videos

    conn.close()
    return funil


# ─── Landing Pages (por página) ──────────────────────────────

def listar_landing_pages(dias=30):
    conn = get_db()
    rows = conn.execute("""
        SELECT url_pagina, COUNT(*) as pageviews,
               COALESCE(AVG(scroll_max), 0) as scroll_medio,
               COALESCE(AVG(CASE WHEN tempo_segundos > 0 THEN tempo_segundos END), 0) as tempo_medio,
               SUM(checkout_clicado) as checkout_clicks
        FROM pageviews
        WHERE data_hora >= datetime('now', ?) AND url_pagina != ''
        GROUP BY url_pagina
        ORDER BY pageviews DESC
    """, (f"-{dias} days",)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def obter_stats_pageviews_por_pagina(url_pagina, dias=30):
    conn = get_db()
    stats = {}
    where = "WHERE data_hora >= datetime('now', ?) AND url_pagina = ?"
    params = [f"-{dias} days", url_pagina]

    stats["url_pagina"] = url_pagina
    stats["total_pageviews"] = conn.execute(
        f"SELECT COUNT(*) FROM pageviews {where}", params
    ).fetchone()[0]

    stats["scroll_medio"] = conn.execute(
        f"SELECT COALESCE(AVG(scroll_max), 0) FROM pageviews {where}", params
    ).fetchone()[0]

    stats["tempo_medio"] = conn.execute(
        f"SELECT COALESCE(AVG(tempo_segundos), 0) FROM pageviews {where} AND tempo_segundos > 0", params
    ).fetchone()[0]

    stats["checkout_clicks"] = conn.execute(
        f"SELECT COUNT(*) FROM pageviews {where} AND checkout_clicado = 1", params
    ).fetchone()[0]

    for threshold in [25, 50, 75, 100]:
        count = conn.execute(
            f"SELECT COUNT(*) FROM pageviews {where} AND scroll_max >= ?", params + [threshold]
        ).fetchone()[0]
        stats[f"scroll_{threshold}"] = count

    # Por vídeo/campanha nesta LP
    rows = conn.execute(f"""
        SELECT utm_campaign, COUNT(*) as total,
               AVG(scroll_max) as scroll_medio,
               AVG(CASE WHEN tempo_segundos > 0 THEN tempo_segundos END) as tempo_medio,
               SUM(checkout_clicado) as checkouts
        FROM pageviews {where} AND utm_campaign != ''
        GROUP BY utm_campaign ORDER BY total DESC LIMIT 20
    """, params).fetchall()
    stats["por_video"] = [dict(r) for r in rows]

    # Por dia
    rows = conn.execute(f"""
        SELECT date(data_hora) as dia, COUNT(*) as total
        FROM pageviews {where}
        GROUP BY dia ORDER BY dia
    """, params).fetchall()
    stats["por_dia"] = [dict(r) for r in rows]

    conn.close()
    return stats


# ─── Vídeos (análise por grupo/canal) ────────────────────────

def obter_stats_videos(dias=30, grupo=None, ordenar="cliques", ordem="desc"):
    conn = get_db()
    where_dias = f"AND data_hora >= datetime('now', '-{dias} days')"
    where_dias_vendas = f"AND data_venda >= datetime('now', '-{dias} days')"

    # Pegar todos os vídeos (utm_campaign) que tiveram cliques
    extra = ""
    params = []
    if grupo:
        extra = " AND l.grupo = ?"
        params = [grupo]

    rows = conn.execute(f"""
        SELECT c.utm_campaign, l.grupo, COUNT(*) as cliques
        FROM cliques c
        LEFT JOIN links l ON l.id = c.link_id
        WHERE c.utm_campaign != '' {where_dias} {extra}
        GROUP BY c.utm_campaign
        ORDER BY cliques DESC
        LIMIT 100
    """, params).fetchall()

    videos = []
    for r in rows:
        camp = r["utm_campaign"]
        grp = r["grupo"] or ""

        pv = conn.execute(
            f"SELECT COUNT(*) as total, AVG(scroll_max) as scroll_medio, SUM(checkout_clicado) as checkouts FROM pageviews WHERE utm_campaign = ? {where_dias}",
            (camp,)
        ).fetchone()

        v = conn.execute(
            f"SELECT COUNT(*) as total, COALESCE(SUM(valor), 0) as faturamento FROM vendas WHERE utm_campaign = ? AND status IN ('APPROVED','COMPLETE') {where_dias_vendas}",
            (camp,)
        ).fetchone()

        cliques = r["cliques"]
        vendas = v["total"] if v else 0
        videos.append({
            "video": camp,
            "grupo": grp,
            "cliques": cliques,
            "pageviews": pv["total"] if pv else 0,
            "scroll_medio": round(pv["scroll_medio"] or 0) if pv else 0,
            "checkout_clicks": pv["checkouts"] or 0 if pv else 0,
            "vendas": vendas,
            "faturamento": v["faturamento"] if v else 0,
            "conversao": round(vendas / cliques * 100, 2) if cliques > 0 else 0,
        })

    # Ordenar
    reverse = ordem == "desc"
    if ordenar in ["cliques", "pageviews", "vendas", "faturamento", "conversao", "scroll_medio"]:
        videos.sort(key=lambda x: x.get(ordenar, 0), reverse=reverse)

    conn.close()
    return videos


def obter_grupos_videos(dias=30):
    conn = get_db()
    rows = conn.execute(f"""
        SELECT DISTINCT l.grupo
        FROM cliques c
        JOIN links l ON l.id = c.link_id
        WHERE c.utm_campaign != '' AND l.grupo != ''
        AND c.data_hora >= datetime('now', '-{dias} days')
        ORDER BY l.grupo
    """).fetchall()
    conn.close()
    return [r["grupo"] for r in rows]


def obter_resumo_por_grupo(dias=30):
    conn = get_db()
    where_dias = f"AND c.data_hora >= datetime('now', '-{dias} days')"
    where_dias_vendas = f"AND data_venda >= datetime('now', '-{dias} days')"

    rows = conn.execute(f"""
        SELECT l.grupo, COUNT(*) as cliques, COUNT(DISTINCT c.utm_campaign) as total_videos
        FROM cliques c
        JOIN links l ON l.id = c.link_id
        WHERE l.grupo != '' {where_dias}
        GROUP BY l.grupo
        ORDER BY cliques DESC
    """).fetchall()

    grupos = []
    for r in rows:
        grp = r["grupo"]
        # Vendas do grupo
        v = conn.execute(f"""
            SELECT COUNT(*) as total, COALESCE(SUM(valor), 0) as faturamento
            FROM vendas
            WHERE utm_campaign IN (
                SELECT DISTINCT c2.utm_campaign FROM cliques c2
                JOIN links l2 ON l2.id = c2.link_id
                WHERE l2.grupo = ? AND c2.utm_campaign != ''
            ) AND status IN ('APPROVED','COMPLETE') {where_dias_vendas}
        """, (grp,)).fetchone()

        grupos.append({
            "grupo": grp,
            "total_videos": r["total_videos"],
            "cliques": r["cliques"],
            "vendas": v["total"] if v else 0,
            "faturamento": v["faturamento"] if v else 0,
            "conversao": round((v["total"] / r["cliques"] * 100), 2) if r["cliques"] > 0 and v else 0,
        })

    conn.close()
    return grupos


# ─── A/B Testing ─────────────────────────────────────────────

def criar_ab_test(link_id, url_variante_b, ratio_a=50):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO ab_tests (link_id, url_variante_b, ratio_a) VALUES (?, ?, ?)",
            (link_id, url_variante_b, ratio_a)
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        conn.execute(
            "UPDATE ab_tests SET url_variante_b = ?, ratio_a = ?, ativo = 1 WHERE link_id = ?",
            (url_variante_b, ratio_a, link_id)
        )
        conn.commit()
        return True
    finally:
        conn.close()


def obter_ab_test(link_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM ab_tests WHERE link_id = ?", (link_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def atualizar_ab_test(link_id, url_variante_b=None, ratio_a=None, ativo=None):
    conn = get_db()
    campos = []
    valores = []
    if url_variante_b is not None:
        campos.append("url_variante_b = ?")
        valores.append(url_variante_b)
    if ratio_a is not None:
        campos.append("ratio_a = ?")
        valores.append(ratio_a)
    if ativo is not None:
        campos.append("ativo = ?")
        valores.append(ativo)
    if campos:
        valores.append(link_id)
        conn.execute(f"UPDATE ab_tests SET {', '.join(campos)} WHERE link_id = ?", valores)
        conn.commit()
    conn.close()


def deletar_ab_test(link_id):
    conn = get_db()
    conn.execute("DELETE FROM ab_tests WHERE link_id = ?", (link_id,))
    conn.commit()
    conn.close()


def obter_stats_ab(link_id):
    conn = get_db()
    stats = {"A": {}, "B": {}}
    for variante in ["A", "B"]:
        stats[variante]["total"] = conn.execute(
            "SELECT COUNT(*) FROM cliques WHERE link_id = ? AND variante = ?",
            (link_id, variante)
        ).fetchone()[0]
        stats[variante]["hoje"] = conn.execute(
            "SELECT COUNT(*) FROM cliques WHERE link_id = ? AND variante = ? AND date(data_hora) = date('now')",
            (link_id, variante)
        ).fetchone()[0]
        rows = conn.execute("""
            SELECT pais, COUNT(*) as total FROM cliques
            WHERE link_id = ? AND variante = ? AND pais != ''
            GROUP BY pais ORDER BY total DESC LIMIT 5
        """, (link_id, variante)).fetchall()
        stats[variante]["paises"] = [dict(r) for r in rows]
        rows = conn.execute("""
            SELECT dispositivo, COUNT(*) as total FROM cliques
            WHERE link_id = ? AND variante = ? AND dispositivo != ''
            GROUP BY dispositivo ORDER BY total DESC
        """, (link_id, variante)).fetchall()
        stats[variante]["dispositivos"] = [dict(r) for r in rows]
    conn.close()
    return stats


def listar_ab_tests():
    conn = get_db()
    rows = conn.execute("""
        SELECT ab.*, l.slug FROM ab_tests ab
        JOIN links l ON l.id = ab.link_id
        WHERE l.ativo = 1
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Links com Funil (tabela unificada) ──────────────────────

def listar_links_com_funil(dias=30, grupo=None, ordenar="cliques", ordem="desc", busca=None, folder_id=None):
    """Retorna todos os links com métricas completas de funil numa query."""
    conn = get_db()
    where_dias_c = f"AND c.data_hora >= datetime('now', '-{dias} days')"
    where_dias_p = f"AND p.data_hora >= datetime('now', '-{dias} days')"
    where_dias_v = f"AND v.data_venda >= datetime('now', '-{dias} days')"

    extra_where = ""
    params = []
    if grupo:
        extra_where += " AND l.grupo = ?"
        params.append(grupo)
    if folder_id:
        extra_where += " AND l.folder_id = ?"
        params.append(folder_id)
    if busca:
        extra_where += " AND (l.slug LIKE ? OR l.titulo LIKE ? OR l.grupo LIKE ?)"
        params.extend([f"%{busca}%", f"%{busca}%", f"%{busca}%"])

    rows = conn.execute(f"""
        SELECT
            l.id, l.slug, l.url_destino, l.titulo, l.grupo, l.criado_em, l.data_postagem,
            COALESCE(cl.cliques, 0) as cliques,
            COALESCE(pv.pageviews, 0) as pageviews,
            COALESCE(pv.scroll_medio, 0) as scroll_medio,
            COALESCE(pv.checkout_clicks, 0) as checkout_clicks,
            COALESCE(vd.vendas, 0) as vendas,
            COALESCE(vd.receita, 0) as receita,
            CASE WHEN COALESCE(cl.cliques, 0) > 0
                THEN ROUND(COALESCE(vd.vendas, 0) * 100.0 / cl.cliques, 2)
                ELSE 0 END as conversao,
            ab.id as ab_id
        FROM links l
        LEFT JOIN (
            SELECT link_id, COUNT(*) as cliques
            FROM cliques c WHERE 1=1 {where_dias_c}
            GROUP BY link_id
        ) cl ON cl.link_id = l.id
        LEFT JOIN (
            SELECT
                utm_campaign,
                COUNT(*) as pageviews,
                ROUND(AVG(scroll_max)) as scroll_medio,
                SUM(checkout_clicado) as checkout_clicks
            FROM pageviews p WHERE 1=1 {where_dias_p}
            GROUP BY utm_campaign
        ) pv ON pv.utm_campaign = l.slug
        LEFT JOIN (
            SELECT
                utm_source as src,
                COUNT(*) as vendas,
                COALESCE(SUM(valor), 0) as receita
            FROM vendas v
            WHERE status IN ('APPROVED','COMPLETE') {where_dias_v}
            GROUP BY utm_source
        ) vd ON vd.src = l.slug
        LEFT JOIN ab_tests ab ON ab.link_id = l.id AND ab.ativo = 1
        WHERE l.ativo = 1 {extra_where}
        ORDER BY {ordenar} {ordem}
    """, params).fetchall()

    conn.close()
    return [dict(r) for r in rows]


def obter_vendas_por_link(slug, dias=30):
    """Retorna vendas vinculadas a um slug via utm_source."""
    conn = get_db()
    where_dias = f"AND data_venda >= datetime('now', '-{dias} days')"

    vendas = {}
    vendas["total"] = conn.execute(
        f"SELECT COUNT(*) FROM vendas WHERE utm_source = ? AND status IN ('APPROVED','COMPLETE') {where_dias}", (slug,)
    ).fetchone()[0]

    vendas["receita"] = conn.execute(
        f"SELECT COALESCE(SUM(valor), 0) FROM vendas WHERE utm_source = ? AND status IN ('APPROVED','COMPLETE') {where_dias}", (slug,)
    ).fetchone()[0]

    # Por país
    rows = conn.execute(f"""
        SELECT COALESCE(pais, '-') as pais, COUNT(*) as total FROM vendas
        WHERE utm_source = ? AND status IN ('APPROVED','COMPLETE') {where_dias} AND pais != ''
        GROUP BY pais ORDER BY total DESC LIMIT 10
    """, (slug,)).fetchall()
    vendas["paises"] = [dict(r) for r in rows]

    # Por produto
    rows = conn.execute(f"""
        SELECT produto, COUNT(*) as total, COALESCE(SUM(valor), 0) as receita FROM vendas
        WHERE utm_source = ? AND status IN ('APPROVED','COMPLETE') {where_dias}
        GROUP BY produto ORDER BY total DESC
    """, (slug,)).fetchall()
    vendas["produtos"] = [dict(r) for r in rows]

    # Por hora
    rows = conn.execute(f"""
        SELECT CAST(strftime('%H', data_venda) AS INTEGER) as hora, COUNT(*) as total FROM vendas
        WHERE utm_source = ? AND status IN ('APPROVED','COMPLETE') {where_dias}
        GROUP BY hora ORDER BY hora
    """, (slug,)).fetchall()
    vendas["por_hora"] = [dict(r) for r in rows]

    # Recentes
    rows = conn.execute(f"""
        SELECT produto, valor, pais, data_venda FROM vendas
        WHERE utm_source = ? AND status IN ('APPROVED','COMPLETE') {where_dias}
        ORDER BY data_venda DESC LIMIT 10
    """, (slug,)).fetchall()
    vendas["recentes"] = [dict(r) for r in rows]

    conn.close()
    return vendas


def obter_detalhes_link(link_id, dias=30):
    """Retorna detalhes expandidos de um link (país, device, UTMs, landing page stats)."""
    conn = get_db()
    where_dias = f"AND data_hora >= datetime('now', '-{dias} days')"

    detalhes = {}

    # Pais
    rows = conn.execute(f"""
        SELECT pais, COUNT(*) as total FROM cliques
        WHERE link_id = ? {where_dias} AND pais != ''
        GROUP BY pais ORDER BY total DESC LIMIT 10
    """, (link_id,)).fetchall()
    detalhes["paises"] = [dict(r) for r in rows]

    # Dispositivo
    rows = conn.execute(f"""
        SELECT dispositivo, COUNT(*) as total FROM cliques
        WHERE link_id = ? {where_dias} AND dispositivo != ''
        GROUP BY dispositivo ORDER BY total DESC
    """, (link_id,)).fetchall()
    detalhes["dispositivos"] = [dict(r) for r in rows]

    # Horários
    rows = conn.execute(f"""
        SELECT CAST(strftime('%H', data_hora) AS INTEGER) as hora, COUNT(*) as total
        FROM cliques WHERE link_id = ? {where_dias}
        GROUP BY hora ORDER BY hora
    """, (link_id,)).fetchall()
    detalhes["por_hora"] = [dict(r) for r in rows]

    # UTM sources
    rows = conn.execute(f"""
        SELECT utm_source, COUNT(*) as total FROM cliques
        WHERE link_id = ? {where_dias} AND utm_source != ''
        GROUP BY utm_source ORDER BY total DESC LIMIT 10
    """, (link_id,)).fetchall()
    detalhes["utm_sources"] = [dict(r) for r in rows]

    # Por dia (para gráfico de evolução)
    rows = conn.execute(f"""
        SELECT date(data_hora) as dia, COUNT(*) as cliques FROM cliques
        WHERE link_id = ? {where_dias}
        GROUP BY dia ORDER BY dia
    """, (link_id,)).fetchall()
    detalhes["por_dia"] = [dict(r) for r in rows]

    # Buscar slug para pegar pageviews
    slug_row = conn.execute("SELECT slug FROM links WHERE id = ?", (link_id,)).fetchone()
    slug = slug_row["slug"] if slug_row else ""

    # Landing page stats (scroll distribution)
    if slug:
        where_pv = f"WHERE utm_campaign = ? AND data_hora >= datetime('now', '-{dias} days')"
        detalhes["tempo_medio"] = conn.execute(
            f"SELECT COALESCE(AVG(CASE WHEN tempo_segundos > 0 THEN tempo_segundos END), 0) FROM pageviews {where_pv}",
            (slug,)
        ).fetchone()[0]

        for threshold in [25, 50, 75, 100]:
            count = conn.execute(
                f"SELECT COUNT(*) FROM pageviews {where_pv} AND scroll_max >= ?",
                (slug, threshold)
            ).fetchone()[0]
            detalhes[f"scroll_{threshold}"] = count

    conn.close()
    return detalhes


# ─── Grupos de Produtos ──────────────────────────────────────

def listar_product_groups():
    conn = get_db()
    rows = conn.execute("SELECT * FROM product_groups ORDER BY nome").fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        d["produtos"] = [p.strip() for p in (d["produtos"] or "").split("|") if p.strip()]
        result.append(d)
    return result


def criar_product_group(nome, produtos):
    conn = get_db()
    conn.execute("INSERT INTO product_groups (nome, produtos) VALUES (?, ?)", (nome, "|".join(produtos)))
    conn.commit()
    gid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return gid


def atualizar_product_group(group_id, nome, produtos):
    conn = get_db()
    conn.execute("UPDATE product_groups SET nome = ?, produtos = ? WHERE id = ?", (nome, "|".join(produtos), group_id))
    conn.commit()
    conn.close()


def deletar_product_group(group_id):
    conn = get_db()
    conn.execute("DELETE FROM product_groups WHERE id = ?", (group_id,))
    conn.commit()
    conn.close()


# ─── Grupos de Links ─────────────────────────────────────────

def _resolver_slugs_grupo(padrao, extras, excluidos, todos_slugs):
    """Resolve a lista final de slugs do grupo aplicando padrao + extras - excluidos."""
    import re
    slugs = set()
    if padrao:
        # Converte wildcards * em .* para regex
        regex_str = re.escape(padrao).replace(r'\*', '.*')
        try:
            regex = re.compile(f'^{regex_str}$', re.IGNORECASE)
            for s in todos_slugs:
                if regex.match(s):
                    slugs.add(s)
        except re.error:
            pass
    for s in extras:
        if s:
            slugs.add(s)
    for s in excluidos:
        slugs.discard(s)
    return sorted(slugs)


def listar_link_groups():
    conn = get_db()
    rows = conn.execute("SELECT * FROM link_groups ORDER BY nome").fetchall()
    todos_slugs = [r["slug"] for r in conn.execute("SELECT slug FROM links WHERE ativo = 1").fetchall()]
    conn.close()
    result = []
    for r in rows:
        d = dict(r)
        extras = [s.strip() for s in (d.get("slugs_extras") or "").split("|") if s.strip()]
        excluidos = [s.strip() for s in (d.get("slugs_excluidos") or "").split("|") if s.strip()]
        d["slugs_extras"] = extras
        d["slugs_excluidos"] = excluidos
        d["slugs_resolvidos"] = _resolver_slugs_grupo(d.get("padrao") or "", extras, excluidos, todos_slugs)
        result.append(d)
    return result


def criar_link_group(nome, padrao, slugs_extras=None, slugs_excluidos=None):
    conn = get_db()
    conn.execute(
        "INSERT INTO link_groups (nome, padrao, slugs_extras, slugs_excluidos) VALUES (?, ?, ?, ?)",
        (nome, padrao or "", "|".join(slugs_extras or []), "|".join(slugs_excluidos or []))
    )
    conn.commit()
    gid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return gid


def atualizar_link_group(group_id, nome, padrao, slugs_extras=None, slugs_excluidos=None):
    conn = get_db()
    conn.execute(
        "UPDATE link_groups SET nome = ?, padrao = ?, slugs_extras = ?, slugs_excluidos = ? WHERE id = ?",
        (nome, padrao or "", "|".join(slugs_extras or []), "|".join(slugs_excluidos or []), group_id)
    )
    conn.commit()
    conn.close()


def deletar_link_group(group_id):
    conn = get_db()
    conn.execute("DELETE FROM link_groups WHERE id = ?", (group_id,))
    conn.commit()
    conn.close()


# ─── Canais YouTube ──────────────────────────────────────────

def listar_canais():
    conn = get_db()
    rows = conn.execute("SELECT * FROM canais_youtube ORDER BY nome").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def adicionar_canal(channel_id, nome="", tag="", slug_pagina="", thumb="", inscritos=0, total_videos=0):
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO canais_youtube (channel_id, nome, tag, slug_pagina, thumb, inscritos, total_videos) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (channel_id, nome, tag, slug_pagina, thumb, inscritos, total_videos)
        )
        conn.commit()
        return True
    except:
        return False
    finally:
        conn.close()


def atualizar_canal(channel_id, tag="", slug_pagina=""):
    conn = get_db()
    conn.execute(
        "UPDATE canais_youtube SET tag = ?, slug_pagina = ? WHERE channel_id = ?",
        (tag, slug_pagina, channel_id)
    )
    conn.commit()
    conn.close()


def remover_canal(channel_id):
    conn = get_db()
    conn.execute("DELETE FROM canais_youtube WHERE channel_id = ?", (channel_id,))
    conn.commit()
    conn.close()


# ─── Pastas ──────────────────────────────────────────────────

def listar_pastas():
    conn = get_db()
    rows = conn.execute("SELECT * FROM folders ORDER BY ordem, nome").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def criar_pasta(nome, parent_id=None):
    conn = get_db()
    conn.execute("INSERT INTO folders (nome, parent_id) VALUES (?, ?)", (nome, parent_id))
    conn.commit()
    folder_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return folder_id


def renomear_pasta(folder_id, nome):
    conn = get_db()
    conn.execute("UPDATE folders SET nome = ? WHERE id = ?", (nome, folder_id))
    conn.commit()
    conn.close()


def deletar_pasta(folder_id):
    conn = get_db()
    # Mover subpastas para o pai da pasta deletada
    pasta = conn.execute("SELECT parent_id FROM folders WHERE id = ?", (folder_id,)).fetchone()
    parent = pasta["parent_id"] if pasta else None
    conn.execute("UPDATE folders SET parent_id = ? WHERE parent_id = ?", (parent, folder_id))
    # Desvincular links desta pasta
    conn.execute("UPDATE links SET folder_id = NULL WHERE folder_id = ?", (folder_id,))
    # Deletar pasta
    conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
    conn.commit()
    conn.close()


def mover_links_para_pasta(folder_id, link_ids=None, grupo=None):
    """Move links para uma pasta. Pode ser por IDs ou por grupo."""
    conn = get_db()
    if link_ids:
        placeholders = ",".join("?" * len(link_ids))
        conn.execute(f"UPDATE links SET folder_id = ? WHERE id IN ({placeholders})", [folder_id] + link_ids)
    elif grupo is not None:
        conn.execute("UPDATE links SET folder_id = ? WHERE grupo = ? AND ativo = 1", (folder_id, grupo))
    conn.commit()
    conn.close()


def contar_links_por_pasta(folder_id):
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM links WHERE folder_id = ? AND ativo = 1", (folder_id,)).fetchone()[0]
    conn.close()
    return count


def obter_grupos_por_pasta(folder_id):
    """Retorna os grupos (distintos) dos links dentro de uma pasta."""
    conn = get_db()
    rows = conn.execute("""
        SELECT grupo, COUNT(*) as total FROM links
        WHERE folder_id = ? AND ativo = 1 AND grupo != ''
        GROUP BY grupo ORDER BY grupo DESC
    """, (folder_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def obter_grupos_sem_pasta():
    """Retorna grupos de links que NÃO estão em nenhuma pasta."""
    conn = get_db()
    rows = conn.execute("""
        SELECT grupo, COUNT(*) as total FROM links
        WHERE (folder_id IS NULL) AND ativo = 1 AND grupo != ''
        GROUP BY grupo ORDER BY grupo DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── Templates de Links ──────────────────────────────────────

def listar_nomes_templates():
    conn = get_db()
    rows = conn.execute("SELECT DISTINCT template_name FROM link_templates ORDER BY template_name").fetchall()
    conn.close()
    return [r["template_name"] for r in rows]


def listar_templates(nome=None):
    conn = get_db()
    if nome:
        rows = conn.execute("SELECT * FROM link_templates WHERE template_name = ? ORDER BY ordem, id", (nome,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM link_templates ORDER BY template_name, ordem, id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def salvar_templates(nome, templates):
    """Salva templates com um nome. Substitui se já existir."""
    conn = get_db()
    conn.execute("DELETE FROM link_templates WHERE template_name = ?", (nome,))
    for i, t in enumerate(templates):
        conn.execute(
            "INSERT INTO link_templates (template_name, slug_base, titulo, url_destino, grupo, ordem) VALUES (?, ?, ?, ?, ?, ?)",
            (nome, t.get("slug_base", ""), t.get("titulo", ""), t.get("url_destino", ""), t.get("grupo", ""), i)
        )
    conn.commit()
    conn.close()


def deletar_template(nome):
    conn = get_db()
    conn.execute("DELETE FROM link_templates WHERE template_name = ?", (nome,))
    conn.commit()
    conn.close()


# ─── Criação em Lote ─────────────────────────────────────────

def criar_links_em_lote(links_data):
    conn = get_db()
    criados = []
    erros = []
    for item in links_data:
        try:
            conn.execute(
                "INSERT INTO links (slug, url_destino, titulo, grupo, repassar_params, data_postagem) VALUES (?, ?, ?, ?, ?, ?)",
                (item["slug"], item["url_destino"], item.get("titulo", ""),
                 item.get("grupo", ""), item.get("repassar_params", 1), item.get("data_postagem", ""))
            )
            criados.append(item["slug"])
        except sqlite3.IntegrityError:
            erros.append(item["slug"])
    conn.commit()
    conn.close()
    return {"criados": criados, "erros": erros}
