# Link Tracker

Self-hosted link tracking and sales analytics platform, designed for creators who drive traffic from YouTube to affiliate or product landing pages.

It combines a link shortener with full-funnel tracking (clicks → pageviews → scroll → checkout → sales) and a sales dashboard that can ingest Hotmart webhooks and CSV exports.

![badge](https://img.shields.io/badge/license-MIT-green) ![badge](https://img.shields.io/badge/python-3.11+-blue) ![badge](https://img.shields.io/badge/react-18+-blue)

---

## Features

- **Short links with tracking** — every click logs country, device, UTMs, A/B variant
- **Landing page tracking** — one `<script>` tag captures pageviews, scroll depth, time on page, and checkout clicks
- **Hotmart integration** — receive sale events via webhook, sync historical data via API, or import CSV exports
- **Sales dashboard** — filter by product, status, campaign, period; group products; compare groups over time
- **Link analysis** — compare individual slugs over time, or create custom groups with wildcards (`*-rmk`, `channel-name-*`)
- **YouTube integration** — register channels, pull recent videos via YouTube Data API, and match videos to link tracker data
- **Bulk link creation** — create multiple links at once with templates
- **Folders** — organize groups in a hierarchy
- **Self-hosted** — single Docker container, SQLite database, no external dependencies beyond optional integrations

---

## Stack

- **Backend**: FastAPI (Python 3.11+), SQLite
- **Frontend**: React 18 + Vite (CSS modules, no Tailwind), Recharts
- **Deploy**: Docker / Docker Compose

---

## Quick start (Docker)

```bash
git clone https://github.com/YOUR_USERNAME/link-tracker-piter.git
cd link-tracker-piter

# Configure environment
cp .env.example .env
# Edit .env and set at minimum:
#   DASHBOARD_PASSWORD=your-strong-password
#   DASHBOARD_SECRET=$(python -c "import secrets; print(secrets.token_hex(32))")

# Build frontend
cd frontend2
npm install
npm run build -- --outDir ../frontend_dist
cd ..

# Start
docker compose up -d

# Logs
docker compose logs -f
```

Open `http://localhost:8080/dashboard` and log in with the credentials from your `.env`.

---

## Local development

```bash
# Backend
python3 -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DASHBOARD_PASSWORD=admin
export DASHBOARD_SECRET=dev-secret
python -m uvicorn app:app --reload --port 8080

# Frontend (in a second terminal)
cd frontend2
npm install
npm run dev  # runs on :3000, proxies /api to :8080
```

Open `http://localhost:3000`.

---

## Configuration

All configuration is done via environment variables. See [`.env.example`](.env.example) for the full list.

| Variable | Required | Description |
|---|---|---|
| `DASHBOARD_PASSWORD` | yes | Admin login password |
| `DASHBOARD_SECRET` | yes | Cookie signing key (generate with `secrets.token_hex(32)`) |
| `DASHBOARD_USER` | no | Admin username (default `admin`) |
| `HOTMART_CLIENT_ID` | no | Hotmart API client ID |
| `HOTMART_CLIENT_SECRET` | no | Hotmart API client secret |
| `HOTMART_BASIC_TOKEN` | no | Base64 of `client_id:client_secret` |
| `HOTMART_HOTTOK` | no | Webhook signature token |
| `YOUTUBE_API_KEY` | no | YouTube Data API v3 key |
| `ANTHROPIC_API_KEY` | no | Used by the optional insights feature |
| `TZ` | no | Timezone (default `America/Sao_Paulo`) |

---

## Exposing to the internet

Point a domain at your server and put a reverse proxy (Caddy, Nginx, Traefik) in front of port `8080`. For example with Caddy:

```caddy
your-domain.com {
    reverse_proxy localhost:8080
}
```

Then add the tracker snippet to every landing page you want to track:

```html
<script src="https://your-domain.com/static/tracker.js" data-checkout="a[href*='hotmart']"></script>
```

The `data-checkout` selector should match the buy button on your landing page — the script rewrites its URL to include `src=<slug>` so Hotmart can attribute the sale back to the originating link.

---

## Data model

The SQLite schema lives in [`database.py`](database.py). Core tables:

- **links** — shortened links (slug → destination URL, group, folder, posting date)
- **cliques** — every redirect click (country, device, UTM params, A/B variant)
- **pageviews** — sessions on landing pages (scroll %, time, checkout clicks)
- **vendas** — sales from Hotmart (transaction ID, amount, currency, buyer, UTM attribution)
- **folders**, **ab_tests**, **canais_youtube**, **link_groups**, **product_groups**, **link_templates**

The database is auto-created on first startup in `./dados/links.db`.

---

## Endpoints

The app exposes a JSON API under `/api/*` (session-authenticated) plus the public tracking endpoints:

- `GET /{slug}` — 302 redirect + log click
- `POST /api/track/pageview` — tracker.js pings
- `POST /api/track/scroll`
- `POST /api/track/checkout-click`
- `POST /api/hotmart/webhook` — Hotmart webhook v2.0.0

For the full authenticated API surface, see the route handlers in [`app.py`](app.py).

---

## License

[MIT](LICENSE) — use it, fork it, sell it, whatever. Credit is appreciated but not required.

---

## Credits

Built by [Piter Moreira Violim](https://github.com/YOUR_USERNAME). Contributions and forks welcome.
