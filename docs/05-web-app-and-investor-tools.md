# 05 · Web Application, Investor Tools & Deployment

ARVIA is structured as a multi-page Django web application with a unified **Zerodha Kite-inspired** design system supporting both **Dark** and **Light** modes.

---

## 1. Web Pages & User Journeys

- **Dashboard (`/`):** A calm 2-column workspace for everyday investors:
  - Left rail: Searchable NSE coverage universe, personal watchlist, and 10 featured stocks.
  - Main area: Price chart (`1M`–`5Y`), 4 market KPIs, unified **ARVIA Outlook** card (`5D / 20D / 60D` + custom horizon, Fused Score gauge, 3-module driver pills, plain-English summary), and a tabbed **Paper Portfolio / Market Headlines** panel.
- **Daily Digest (`/digest/`):** A 2-minute daily summary showing NIFTY 50, India VIX, leading/lagging sectors, your watchlist's 20D fused setups & news sentiment, and the Top 3 Strongest / Top 3 Lagging setups.
- **Top Setups Screener (`/screener/`):** Scans all 101 tracked NSE stocks with filters for horizon, setup tier, positive news sentiment, high conviction, and sector.
- **Model Lab (`/models/`):** Per-stock 2024–2026 hold-out backtest comparison (ARVIA Strategy vs. Buy & Hold equity curves, side-by-side stock comparison, Pilot Universe leaderboard) plus collapsible global 9-model diagnostics.
- **Investor Tools (`/tools/`):** Plain-English metric decoder, scam/hype tip detector, fee-leak finder, and inflation-aware goal simulator.

---

## 2. Deployment & Local Infrastructure

```mermaid
flowchart LR
    Host["Host Machine\nOllama (127.0.0.1:11434)\nqwen2.5:1.5b"] <--> Container["Docker Container\n(network_mode: host)\nGunicorn + Django :8000"]
```

- **Private Local AI:** `docker-compose.yml` uses `network_mode: host` so the container communicates with Ollama privately on `127.0.0.1:11434` without exposing the LLM port publicly.
- **Fast Builds:** `.dockerignore` excludes `.venv/` and local caches from the Docker build context.
- **Auth & Session Safety:** `LoginView` uses `never_cache` + `redirect_authenticated_user=True`, and a custom `csrf_failure` handler redirects cleanly instead of showing dead-end 403 pages.
