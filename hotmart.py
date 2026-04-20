import os
import httpx
from datetime import datetime, timedelta
from database import registrar_venda

HOTMART_CLIENT_ID = os.environ.get("HOTMART_CLIENT_ID", "")
HOTMART_CLIENT_SECRET = os.environ.get("HOTMART_CLIENT_SECRET", "")
HOTMART_BASIC_TOKEN = os.environ.get("HOTMART_BASIC_TOKEN", "")
HOTMART_HOTTOK = os.environ.get("HOTMART_HOTTOK", "")

TOKEN_CACHE = {"token": None, "expires": 0}

AUTH_URL = "https://api-sec-vlc.hotmart.com/security/oauth/token"
API_BASE = "https://developers.hotmart.com/payments/api/v1"


async def obter_token():
    now = datetime.now().timestamp()
    if TOKEN_CACHE["token"] and TOKEN_CACHE["expires"] > now:
        return TOKEN_CACHE["token"]

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            AUTH_URL,
            params={"grant_type": "client_credentials", "client_id": HOTMART_CLIENT_ID, "client_secret": HOTMART_CLIENT_SECRET},
            headers={"Authorization": f"Basic {HOTMART_BASIC_TOKEN}"}
        )
        resp.raise_for_status()
        data = resp.json()
        TOKEN_CACHE["token"] = data["access_token"]
        TOKEN_CACHE["expires"] = now + data.get("expires_in", 3600) - 60
        return TOKEN_CACHE["token"]


async def sync_vendas(dias=30):
    if not HOTMART_CLIENT_ID or not HOTMART_CLIENT_SECRET or not HOTMART_BASIC_TOKEN:
        raise Exception("Credenciais da Hotmart não configuradas. Configure HOTMART_CLIENT_ID, HOTMART_CLIENT_SECRET e HOTMART_BASIC_TOKEN como variáveis de ambiente no serviço.")
    token = await obter_token()
    start_date = int((datetime.now() - timedelta(days=dias)).timestamp() * 1000)
    end_date = int(datetime.now().timestamp() * 1000)

    total_synced = 0
    page_token = None

    async with httpx.AsyncClient(timeout=30) as client:
        while True:
            params = {
                "start_date": start_date,
                "end_date": end_date,
                "transaction_status": "APPROVED,COMPLETE",
            }
            if page_token:
                params["page_token"] = page_token

            resp = await client.get(
                f"{API_BASE}/sales/history",
                params=params,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json"
                }
            )
            resp.raise_for_status()
            data = resp.json()

            items = data.get("items", [])
            if not items:
                break

            for item in items:
                purchase = item.get("purchase", {})
                product = item.get("product", {})
                buyer = item.get("buyer", {})
                # Preço e comissão
                price = purchase.get("price", {}) or item.get("price", {})
                hotmart_fee = purchase.get("hotmart_fee", {})
                valor_venda = price.get("value", 0)
                taxa = hotmart_fee.get("total", 0) if hotmart_fee else 0
                comissao = valor_venda - taxa  # Valor líquido recebido

                transaction_id = purchase.get("transaction", "")
                if not transaction_id:
                    continue

                # Converter timestamp para datetime string
                order_date = purchase.get("order_date", 0)
                if order_date:
                    data_venda = datetime.fromtimestamp(order_date / 1000).strftime("%Y-%m-%d %H:%M:%S")
                else:
                    data_venda = ""

                # Extrair tracking/UTM do hotmart (campo tracking)
                tracking = purchase.get("tracking", {})
                utm_source = tracking.get("source", "") if tracking else ""

                registrar_venda(
                    transaction_id=transaction_id,
                    produto=product.get("name", ""),
                    valor=comissao,
                    moeda=price.get("currency_code", "USD"),
                    status=purchase.get("status", ""),
                    comprador_email=buyer.get("email", ""),
                    comprador_nome=buyer.get("name", ""),
                    pais=buyer.get("address", {}).get("country", "") if buyer.get("address") else "",
                    data_venda=data_venda,
                    utm_source=utm_source,
                    utm_campaign=tracking.get("source_sck", "") if tracking else ""
                )
                total_synced += 1

            page_token = data.get("page_token")
            if not page_token:
                break

    return total_synced


def processar_webhook(data):
    """Processa webhook do Hotmart v2.0.0"""
    # v2.0.0: hottok pode vir no payload ou como header separado
    hottok = data.get("hottok", "")
    version = data.get("version", "")

    # Para v1 com hottok, validar
    if hottok and HOTMART_HOTTOK and hottok != HOTMART_HOTTOK:
        return False, "Token inválido"

    event = data.get("event", "")
    payload = data.get("data", {})

    # Mapear status do webhook
    status_map = {
        "PURCHASE_APPROVED": "APPROVED",
        "PURCHASE_COMPLETE": "COMPLETE",
        "PURCHASE_CANCELED": "CANCELED",
        "PURCHASE_REFUNDED": "REFUNDED",
        "PURCHASE_DELAYED": "DELAYED",
        "PURCHASE_PROTEST": "PROTEST",
        "PURCHASE_CHARGEBACK": "CHARGEBACK",
    }
    status = status_map.get(event, event)

    purchase = payload.get("purchase", {})
    product = payload.get("product", {})
    buyer = payload.get("buyer", {})
    commissions = payload.get("commissions", [])

    transaction_id = purchase.get("transaction", "")
    if not transaction_id:
        return False, "Sem transaction_id"

    # Produto
    product_name = product.get("name", "")

    # Comissão do produtor (não marketplace)
    valor = 0
    moeda = "USD"
    for comm in commissions:
        if comm.get("source") == "PRODUCER":
            valor = comm.get("value", 0)
            moeda = comm.get("currency_value", "USD")
            break
    # Fallback: se não achou comissão, usar preço da compra
    if not valor:
        price = purchase.get("price", {})
        valor = price.get("value", 0)
        moeda = price.get("currency_value", "USD")

    # Comprador
    email = buyer.get("email", "")
    nome = buyer.get("name", "")
    pais = buyer.get("address", {}).get("country", "") if buyer.get("address") else ""

    # Tracking/UTM - v2 usa purchase.origin
    origin = purchase.get("origin", {}) or {}
    utm_source = origin.get("src", "")
    utm_campaign = origin.get("sck", "")

    # Fallback para v1 (tracking)
    if not utm_source:
        tracking = purchase.get("tracking", {}) or {}
        utm_source = tracking.get("source", "") or tracking.get("src", "")
        utm_campaign = tracking.get("source_sck", "") or tracking.get("sck", "")

    # Data da venda
    approved_date = purchase.get("approved_date", 0) or purchase.get("order_date", 0)
    if approved_date:
        data_venda = datetime.fromtimestamp(approved_date / 1000).strftime("%Y-%m-%d %H:%M:%S")
    else:
        data_venda = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    registrar_venda(
        transaction_id=transaction_id,
        produto=product_name,
        valor=float(valor) if valor else 0,
        moeda=moeda,
        status=status,
        comprador_email=email,
        comprador_nome=nome,
        pais=pais,
        data_venda=data_venda,
        utm_source=utm_source,
        utm_campaign=utm_campaign
    )

    return True, f"Venda {transaction_id} registrada ({status})"
