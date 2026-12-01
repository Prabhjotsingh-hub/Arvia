# ARVIA — Stock Research & Forecasting Platform

**ARVIA** is a Django-based financial research, ML forecasting, and portfolio analytics web application designed to make Indian equity (NSE) research clear and accessible.

> **Disclaimer:** ARVIA is a research and decision-support tool for educational and analytical use. It is not a SEBI-registered Investment Adviser or Research Analyst and does not provide BUY/SELL recommendations or execute trades.

---

## Key Features

- **Dashboard (`/`)**: Clean 2-column trader workspace with a live watchlist, interactive price charts (`1M`–`5Y`), a unified **ARVIA Outlook** card (with `5D / 20D / 60D` + custom `1–120D` horizons, 3-module Fused Score gauge, and plain-English summary), plus **Paper Portfolio** and **Market Headlines** tabs.
- **Daily Digest (`/digest/`)**: 2-minute market briefing showing NIFTY 50, India VIX, leading/lagging sectors, your watchlist's 20D fused setups & news sentiment, and the Top 3 Strongest / Top 3 Lagging setups.
- **Top Setups Screener (`/screener/`)**: Scans all 101 tracked NSE stocks with filters for horizon (`5D / 20D / 60D`), fused setup tier, news sentiment, sector, and search.
- **Research Briefs (`/research/`)**: Detailed stock reports with selectable view modes (`Quick Summary`, `Drivers & Risks`, `Models & News`, `Full Report`) and human-in-the-loop analyst approval.
- **Correlation Map (`/research/correlation/`)**: Return correlation, stress-regime correlation, sector correlation heatmaps, and Hierarchical Risk Parity (HRP) framing.
- **Model Lab (`/models/`)**: Per-stock 2024–2026 hold-out backtest comparison (ARVIA Strategy vs. Buy & Hold equity curves, side-by-side stock comparison, Pilot Universe leaderboard) and global 9-model benchmark diagnostics.
- **Hana Anchor (`/anchor/`)**: Interactive Live2D + voice research co-pilot powered by local Ollama (`qwen2.5:1.5b`) and `edge-tts`, featuring embedded Chart.js diagrams, `⏸ Pause` / `🔊 Mute` controls, and `↺ New chat` reset.
- **Investor Tools (`/tools/`)**: Plain-English metric decoder, scam/hype tip detector, fee-leak finder, and goal simulator.
- **Light & Dark Mode**: Persistent theme toggle in the top navigation bar.

---

## Tech Stack

- **Backend**: Python 3.12, Django (`>=5.0,<7.0`), Gunicorn, WhiteNoise
- **ML & Data**: PyTorch, LightGBM, XGBoost, scikit-learn, pandas, NumPy, PyArrow, SciPy, joblib
- **Optional Integrations**: `yfinance`, `edge-tts`, `transformers` (FinBERT when `ARVIA_FINBERT=1`), local **Ollama** (`qwen2.5:1.5b`)
- **Frontend**: Django templates, vanilla JS, CSS, Chart.js, Marked, PixiJS / Live2D

---

## Quick Start

### Option 1: Docker Compose (Recommended)

From `arvia_files/`:

```bash
# Optional: pull the lightweight local LLM on your host for Hana & brief summaries
ollama pull qwen2.5:1.5b

# Build and start ARVIA (uses host networking for private localhost Ollama access)
docker compose up --build
```

Open `http://localhost:8000/`. Demo accounts created by `bootstrap_demo`: `analyst`, `reviewer`, `admin` (password `arvia@2026`).

### Option 2: Local Python (`uv` / `venv`)

From `arvia_files/`:

```bash
uv venv .venv
source .venv/bin/activate
uv pip install -r requirements.txt

python manage.py migrate
python manage.py bootstrap_demo
python manage.py runserver
```

---

## Common Management Commands

Run from `arvia_files/`:

```bash
python manage.py fetch_data          # Fetch/refresh NSE EOD data
python manage.py train_models        # Train forecasting models
python manage.py score_predictions   # Score matured live predictions
python manage.py daily_briefs        # Generate daily research briefs
```

---

## Repository Layout

- `arvia_files/` — Main Django application, ML pipeline (`forecasting/`), market data (`market/`), research & fusion (`research/`), Hana avatar (`anchor/`), templates, and static assets.
- `Arvia_models/` — Pre-trained model archives and extracted model directories.
