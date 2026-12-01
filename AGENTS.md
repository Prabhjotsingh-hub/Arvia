# AGENTS.md

Guidance for AI coding agents working in this repository.

## Project Overview

This repository contains **ARVIA**, a Django-based financial forecasting, market research, and portfolio analytics web application.

- **Primary codebase:** `arvia_files/` — The Django application, ML forecasting pipeline, market data services, research tools, and frontend assets. Focus work here unless explicitly asked otherwise.
- **Secondary directory:** `Arvia_models/` — Pre-trained model archives (`.tar.gz`) and extracted model directories (`gcn_lstm_trained`, `gcn_patch_trained`, `gcn_tcn_trained`, `gcn_transformer_trained`, `patch_trained`, `tcn_trained`, `transformer_trained`, `all_models_summary`). Do not extract archives unless explicitly requested.

## Tech Stack (`arvia_files/`)

- **Backend:** Python 3.12, Django (`>=5.0,<7.0`), Gunicorn, WhiteNoise
- **ML & Data:** PyTorch (`torch`), LightGBM, XGBoost, scikit-learn, pandas, NumPy, PyArrow, SciPy, joblib
- **Optional Integrations:** `yfinance` (live intraday bars & market cap), `edge-tts` (neural voice for Hana), `transformers` (FinBERT sentiment when `ARVIA_FINBERT=1`)
- **Frontend:** Django templates (`templates/`), vanilla JS (`static/js/`), CSS (`static/css/`), Chart.js, Marked, PixiJS / Live2D (`static/vendor/`)

## Repository Structure (`arvia_files/`)

- `arvia/` — Django project configuration (`settings.py`, `urls.py`, `wsgi.py`, `asgi.py`)
- `core/` — Dashboard, tools, disclosure views, watchlist/holdings APIs, middleware, signals, and `bootstrap_demo` management command
- `forecasting/` — ML forecasting app:
  - `ml/` — Model architectures (`architectures.py`), dataset (`dataset.py`), feature engineering (`features.py`), training (`training.py`), inference (`inference.py`), and `validation/`
  - `artifacts/` — Saved model weights (`.pth`, `.pkl`), `metrics.json`, `meta.json`, `holdout_predictions.parquet`
  - Management commands: `train_models`, `score_predictions`
- `market/` — Market data providers (`providers.py`), universe (`universe.py`), news (`news.py`), sentiment (`sentiment.py`), services (`services.py`), and `fetch_data` management command
- `research/` — Correlation analysis (`correlation.py`), fusion (`fusion.py`), research briefs, and `daily_briefs` management command
- `anchor/` — Live2D/Hana avatar integration (`views.py`, `urls.py`, `static/anchor/`)
- `templates/` & `static/` — HTML templates, stylesheets, scripts, and vendored libraries

## Common Commands

Run commands from `/home/ani/projects/arvia_files/arvia_files`:

```bash
# Install dependencies
pip install -r requirements.txt

# Database migrations & demo bootstrap
python manage.py migrate
python manage.py bootstrap_demo

# Run development server
python manage.py runserver

# Collect static files (production)
DJANGO_DEBUG=False python manage.py collectstatic --noinput

# Management commands
python manage.py fetch_data
python manage.py train_models
python manage.py score_predictions
python manage.py daily_briefs
```

## Conventions & Guidelines

- **Keep changes scoped:** Focus on `arvia_files/` and avoid modifying `Arvia_models/` or extracting archives unless explicitly requested.
- **Django patterns:** Follow standard Django app boundaries (`core`, `forecasting`, `market`, `research`, `anchor`). Register new routes in the app's `urls.py` and include them in `arvia/urls.py`.
- **ML artifacts:** Trained models and evaluation outputs live in `forecasting/artifacts/`. Be careful not to overwrite or delete `.pth`, `.pkl`, or `.parquet` artifacts unintentionally.
- **Static assets:** Vendored libraries are in `static/vendor/`; custom styles and scripts are in `static/css/` and `static/js/`.
