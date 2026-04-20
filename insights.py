import os
import anthropic
from database import obter_stats_funil, obter_stats_vendas, obter_stats_pageviews, obter_stats_geral

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")


def montar_contexto(dias=30):
    funil = obter_stats_funil(dias=dias)
    vendas = obter_stats_vendas(dias=dias)
    pageviews = obter_stats_pageviews(dias=dias)
    geral = obter_stats_geral()

    ctx = f"""## Dados dos últimos {dias} dias

### Funil Geral
- Cliques nos links: {funil['cliques']}
- Pageviews na landing: {funil['pageviews']}
- Scroll > 50%: {funil['scroll_50']}
- Cliques no checkout: {funil['checkout_clicks']}
- Vendas concluídas: {funil['vendas']}
- Faturamento: ${funil['faturamento']:.2f}

### Taxas de Conversão
"""
    if funil['cliques'] > 0:
        ctx += f"- Clique → Pageview: {funil['pageviews']/funil['cliques']*100:.1f}%\n"
    if funil['pageviews'] > 0:
        ctx += f"- Pageview → Scroll 50%: {funil['scroll_50']/funil['pageviews']*100:.1f}%\n"
        ctx += f"- Pageview → Checkout click: {funil['checkout_clicks']/funil['pageviews']*100:.1f}%\n"
    if funil['checkout_clicks'] > 0:
        ctx += f"- Checkout click → Venda: {funil['vendas']/funil['checkout_clicks']*100:.1f}%\n"
    if funil['cliques'] > 0:
        ctx += f"- Conversão total (clique → venda): {funil['vendas']/funil['cliques']*100:.2f}%\n"

    ctx += f"""
### Landing Pages
- Scroll médio: {pageviews['scroll_medio']:.0f}%
- Tempo médio na página: {pageviews['tempo_medio']:.0f} segundos
- Visitantes que scrollam > 25%: {pageviews.get('scroll_25', 0)}
- Visitantes que scrollam > 50%: {pageviews.get('scroll_50', 0)}
- Visitantes que scrollam > 75%: {pageviews.get('scroll_75', 0)}
- Visitantes que scrollam > 100%: {pageviews.get('scroll_100', 0)}

### Vendas
- Total de vendas: {vendas['total_vendas']}
- Faturamento total: ${vendas['faturamento']:.2f}
- Vendas hoje: {vendas['vendas_hoje']}
"""

    if vendas['por_produto']:
        ctx += "\n### Vendas por Produto\n"
        for p in vendas['por_produto']:
            ctx += f"- {p['produto']}: {p['total']} vendas (${p['faturamento']:.2f})\n"

    if funil['por_video']:
        ctx += "\n### Desempenho por Vídeo\n"
        ctx += "| Vídeo | Cliques | Pageviews | Scroll Médio | Checkout | Vendas | Faturamento |\n"
        ctx += "|-------|---------|-----------|-------------|----------|--------|-------------|\n"
        for v in funil['por_video']:
            ctx += f"| {v['video']} | {v['cliques']} | {v['pageviews']} | {v['scroll_medio']}% | {v['checkout_clicks']} | {v['vendas']} | ${v['faturamento']:.2f} |\n"

    return ctx


async def gerar_insights(pergunta="", dias=30):
    if not ANTHROPIC_API_KEY:
        return "Erro: ANTHROPIC_API_KEY não configurada. Adicione no docker-compose.yml."

    contexto = montar_contexto(dias)

    system_prompt = """Você é um analista de marketing digital especializado em funis de vendas de produtos digitais (Hotmart).
Analise os dados fornecidos e dê insights acionáveis em português brasileiro.
Seja direto, prático e objetivo. Use números e percentuais.
Identifique gargalos no funil e sugira melhorias específicas.
Se houver dados por vídeo, compare o desempenho e identifique padrões."""

    user_msg = contexto
    if pergunta:
        user_msg += f"\n\n### Pergunta do usuário:\n{pergunta}"
    else:
        user_msg += "\n\n### Análise solicitada:\nFaça uma análise completa do funil, identifique gargalos, destaque os melhores e piores desempenhos, e sugira 3-5 ações práticas para melhorar as conversões."

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    message = client.messages.create(
        model="claude-sonnet-4-6-20250514",
        max_tokens=2000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_msg}]
    )

    return message.content[0].text
