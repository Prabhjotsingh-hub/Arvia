# 01 · High-Level System Architecture

**ARVIA** (*A Way to Wealth*) is a financial research, forecasting, and portfolio analytics platform built for Indian equities (NSE). It combines historical price modeling, live market news sentiment, cross-stock correlation analysis, and an interactive AI research anchor (**Hana**) into a single web application.

> **Positioning:** ARVIA is an educational and research decision-support tool. It does not execute trades or provide personalized investment advice.

---

## System Overview

```mermaid
flowchart TB
    User["Everyday Investor / Analyst Browser"] --> Web["Web Application Layer (Django)"]

    subgraph Web["ARVIA Web Platform"]
        Core["Core App\n(Dashboard, Daily Digest, Tools, Auth)"]
        Market["Market Data Service\n(NSE EOD, Indices, News RSS)"]
        Forecast["Forecasting Engine\n(9 ML Models + Ensemble)"]
        Research["Research & Fusion\n(3-Module Score, Briefs, Correlation)"]
        Anchor["Hana AI Anchor\n(Chat, Charts, Voice, Live2D)"]
    end

    Market --> Forecast
    Market --> Research
    Forecast --> Research
    Forecast --> Anchor
    Research --> Anchor
    Market --> Core
    Research --> Core

    Ollama["Local Ollama LLM\n(qwen2.5:1.5b)"] <--> Anchor
    Ollama <--> Research
    TTS["Edge-TTS / Browser Speech"] <--> Anchor
```

---

## Core Modules at a Glance

| Module | Responsibility | Key Outputs |
| :--- | :--- | :--- |
| **Core** | User authentication, watchlists, paper portfolio, Daily Digest, and Investor Tools | Dashboard, `/digest/`, `/tools/` |
| **Market** | Fetches NSE stock & index histories, adjusts corporate actions, and scores Google News RSS headlines | Clean OHLCV + delivery data, sentiment scores |
| **Forecasting** | Runs 9 trained ML models across 3 horizons (`5D`, `20D`, `60D`) and tracks 2024–2026 hold-out performance | Direction odds, volatility range, Model Lab, Screener |
| **Research** | Fuses model forecasts, market/sector relative strength, and news sentiment into plain-English briefs & correlation maps | 3-Module Fused Score (`0–100`), Research Briefs, HRP Map |
| **Anchor (Hana)** | Conversational AI co-pilot with Live2D avatar, voice synthesis, and embedded visual charts | Interactive Q&A, trajectory line graphs, voice playback |

---

## End-to-End Information Flow

1. **Data Ingestion:** Market histories (101 NSE stocks, NIFTY 50, sector indices, India VIX) are cached locally and refreshed on demand.
2. **Feature & Model Inference:** The forecasting engine transforms recent price/volume history into technical, volatility, and relative-strength features, then runs the 9 trained models.
3. **3-Module Fusion:** The research engine blends the model forecast with NIFTY/sector relative strength and live news sentiment to produce a single `0–100` **Fused Score** and plain-English summary.
4. **Delivery:** Users consume insights via the **Dashboard**, **Daily Digest**, **Top Setups Screener**, **Research Briefs**, **Model Lab**, or by asking **Hana** directly.

---

## Documentation Index

- [02 · Data & ML Training Pipeline](file:///home/ani/projects/arvia_files/docs/02-data-and-training-pipeline.md)
- [03 · Fusion Engine, Briefs & Correlation Map](file:///home/ani/projects/arvia_files/docs/03-fusion-and-research-engine.md)
- [04 · Hana AI Anchor Architecture](file:///home/ani/projects/arvia_files/docs/04-hana-ai-anchor.md)
- [05 · Web Application, Investor Tools & Deployment](file:///c:/Users/Hp/OneDrive/Desktop/Arvia/docs/05-web-app-and-investor-tools.md)
- [06 · Forecasting Models: Architecture, Performance & Ensemble](file:///c:/Users/Hp/OneDrive/Desktop/Arvia/docs/06-models-performance-and-ensemble.md)
- [07 · ML Evaluator Viva Defense & Technical Q&A Guide](file:///c:/Users/Hp/OneDrive/Desktop/Arvia/docs/07-ml-viva-defense-qa.md)
