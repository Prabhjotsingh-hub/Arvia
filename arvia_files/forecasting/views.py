from concurrent.futures import ThreadPoolExecutor, wait
import datetime as dt
import logging
import math

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from core.api import api_login_required, err, ok, param
from market import news, providers
from market.universe import PILOT_UNIVERSE, STOCKS, company_name, normalise_symbol, sector_of

from .ml.inference import ArtifactsMissing, get_forecaster
from .ml.training import ALL_MODELS
from .models import PredictionLog

log = logging.getLogger("arvia.forecasting")


def _log_predictions(sym, res, horizons):
    meta = res.get("_meta", {})
    for h in horizons:
        e = res.get(h, {}).get("Ensemble")
        if not e:
            continue
        try:
            PredictionLog.objects.get_or_create(
                symbol=sym, horizon=h, as_of=dt.date.fromisoformat(meta["asOf"]), model="Ensemble",
                defaults={"prob_up": e["probUp"], "expected_return": e["priceReturn"], "base_close": meta["close"]})
        except Exception as exc:
            log.warning("prediction log failed: %s", exc)


@api_login_required
def status(request):
    fc = get_forecaster()
    meta = fc.meta or {}
    return ok({
        "status": "online" if fc.ready else "untrained",
        "modelsLoaded": len(fc.loaded_models()),
        "models": [{"name": m, "type": meta.get("models", {}).get(m, {}).get("type"),
                    "horizons": meta.get("horizons", [])} for m in fc.loaded_models()],
        "allModelNames": ALL_MODELS,
        "trainedAt": meta.get("trained_at"), "dataEnd": meta.get("data_end"),
        "labelledEnd": meta.get("labelled_end"), "splits": meta.get("splits"),
        "nTickers": meta.get("n_tickers"), "device": "cpu",
    })


@api_login_required
@require_http_methods(["GET", "POST"])
def predict(request):
    sym = normalise_symbol(param(request, "symbol", ""))
    model = param(request, "model", "Ensemble")
    try:
        h = int(param(request, "horizon", 5))
    except (TypeError, ValueError):
        return err("horizon must be 5, 20 or 60")
    if h not in (5, 20, 60):
        return err("horizon must be 5, 20 or 60")
    try:
        res = get_forecaster().predict_many([sym], horizons=(h,))
    except ArtifactsMissing as e:
        return err(str(e), 503)
    except providers.DataUnavailable as e:
        return err(str(e), 404)
    if sym not in res:
        return err(f"insufficient history for {sym}", 404)
    _log_predictions(sym, res[sym], (h,))
    p = res[sym][h].get(model)
    if p is None:
        return err(f"model {model} not loaded", 404)
    return ok({**p, "model": model, "horizon": h, "symbol": sym, **res[sym]["_meta"]})


@api_login_required
@require_http_methods(["GET", "POST"])
def predict_all(request):
    sym = normalise_symbol(param(request, "symbol", ""))
    try:
        h = int(param(request, "horizon", 5))
    except (TypeError, ValueError):
        return err("horizon must be 5, 20 or 60")
    if h not in (5, 20, 60):
        return err("horizon must be 5, 20 or 60")
    try:
        res = get_forecaster().predict_many([sym], horizons=(h,))
    except ArtifactsMissing as e:
        return err(str(e), 503)
    except providers.DataUnavailable as e:
        return err(str(e), 404)
    if sym not in res:
        return err(f"insufficient history for {sym}", 404)
    _log_predictions(sym, res[sym], (h,))
    fc = get_forecaster()
    hist = {m: (fc.metrics.get(m, {}).get(str(h), {}) or {}) for m in res[sym][h]}
    return ok({"symbol": sym, "horizon": h, **res[sym]["_meta"], "predictions": res[sym][h],
               "trackRecord": fc.track_record(sym, h),
               "ensembleMembers": (fc.meta or {}).get("ensemble_members", []),
               "testAccuracy": {m: {"accuracy": v.get("accuracy"), "auc": v.get("auc"),
                                     "highConfAccuracy": v.get("high_conf_accuracy"),
                                     "volCorr": v.get("vol_corr")} for m, v in hist.items()}})


def _stock_backtest(fc, sym: str, h: int, panel=None):
    """Compute per-stock hold-out directional accuracy and non-overlapping backtest equity curve."""
    if fc.holdout is None:
        return None
    df = fc.holdout[(fc.holdout.ticker == sym) & (fc.holdout.horizon == h)].sort_values("date")
    if len(df) < 5:
        return None
    hit = (df.p_up >= 0.5) == (df.up == 1)
    hc = df.high_conf.astype(bool)
    acc = round(float(hit.mean()), 4)
    base = round(float((df.up == 1).mean()), 4)
    hc_acc = round(float(hit[hc].mean()), 4) if hc.sum() >= 5 else None
    hc_cov = round(float(hc.mean()), 4)

    equity = []
    strat_ret = None
    bh_ret = None
    if panel is None:
        panel = fc.panel()
    px = panel[panel["Ticker"] == sym]["Close"].sort_index()
    if len(px) > h:
        dates = px.index
        close_vals = px.to_numpy()
        date_to_pos = {d: idx for idx, d in enumerate(dates)}
        pred_map = {d: float(p) for d, p in zip(df.date, df.p_up)}
        strat_eq, bh_eq = 1.0, 1.0
        start_d = df.date.min()
        equity.append({"date": str(start_d.date()), "strategy": 1.0, "buy_hold": 1.0})
        pos = date_to_pos.get(start_d)
        if pos is None:
            idx_arr = dates.searchsorted(start_d)
            pos = int(idx_arr) if idx_arr < len(dates) else None
        while pos is not None and pos + h < len(dates):
            cur_d = dates[pos]
            p_up = pred_map.get(cur_d)
            if p_up is None:
                pos += 1
                continue
            r = float(close_vals[pos + h] / close_vals[pos] - 1.0)
            bh_eq *= (1.0 + r)
            if p_up >= 0.5:
                strat_eq *= (1.0 + r - 0.002)
            equity.append({"date": str(dates[pos + h].date()), "strategy": round(strat_eq, 4), "buy_hold": round(bh_eq, 4)})
            pos += h
        strat_ret = round((strat_eq - 1.0) * 100, 1)
        bh_ret = round((bh_eq - 1.0) * 100, 1)

    return {
        "symbol": sym,
        "name": company_name(sym),
        "n": int(len(df)),
        "from": str(df.date.min().date()),
        "to": str(df.date.max().date()),
        "accuracy": acc,
        "base_rate": base,
        "edge": round(acc - base, 4),
        "hc_accuracy": hc_acc,
        "hc_coverage": hc_cov,
        "strategy_return": strat_ret,
        "buy_hold_return": bh_ret,
        "equity": equity,
    }


@api_login_required
def stock_metrics(request):
    fc = get_forecaster()
    if not fc.ready or fc.holdout is None:
        return err("Hold-out predictions not available yet.", 503)
    sym = normalise_symbol(request.GET.get("symbol", "RELIANCE"))
    cmp_raw = (request.GET.get("compare") or "").strip()
    cmp_sym = normalise_symbol(cmp_raw) if cmp_raw and cmp_raw.lower() != "none" else ""
    try:
        h = int(request.GET.get("horizon", 20))
    except ValueError:
        h = 20
    if h not in (5, 20, 60):
        h = 20

    panel = fc.panel()
    primary = _stock_backtest(fc, sym, h, panel=panel)
    if not primary:
        return err(f"No hold-out data found for {sym} at {h}D.", 404)
    compare = _stock_backtest(fc, cmp_sym, h, panel=panel) if (cmp_sym and cmp_sym != sym) else None

    peers = []
    for p_sym in PILOT_UNIVERSE:
        row = _stock_backtest(fc, p_sym, h, panel=panel)
        if row:
            row.pop("equity", None)
            peers.append(row)
    peers.sort(key=lambda x: x["accuracy"], reverse=True)
    return ok({"horizon": h, "primary": primary, "compare": compare, "peers": peers})


@api_login_required
def metrics(request):
    fc = get_forecaster()
    meta = fc.meta or {}
    return ok({"metrics": fc.metrics, "importance": meta.get("importance", {}),
               "weights": meta.get("ensemble_weights", {}), "splits": meta.get("splits"),
               "trainedAt": meta.get("trained_at"), "labelledEnd": meta.get("labelled_end"),
               "models": meta.get("models", {})})


@staff_member_required
@require_http_methods(["POST"])
def reload_models(request):
    fc = get_forecaster()
    fc.reload()
    fc.panel(refresh=True)
    return ok({"status": "reloaded", "modelsLoaded": len(fc.loaded_models())})


@login_required
def model_lab(request):
    fc = get_forecaster()
    live = PredictionLog.objects.exclude(correct=None)
    live_stats = {}
    for h in (5, 20, 60):
        q = live.filter(horizon=h)
        n = q.count()
        if n:
            live_stats[h] = {"n": n, "accuracy": round(100 * q.filter(correct=True).count() / n, 1)}
    avail_tickers = sorted(fc.holdout["ticker"].unique().tolist()) if fc.holdout is not None else sorted(STOCKS)
    return render(request, "forecasting/model_lab.html",
                  {"nav": "models", "meta": fc.meta or {}, "ready": fc.ready, "live_stats": live_stats,
                   "pending": PredictionLog.objects.filter(correct=None).count(),
                   "universe": avail_tickers, "pilot": PILOT_UNIVERSE})


def _fetch_sentiment_batch(symbols: list[str], timeout_sec: float = 5.0) -> dict:
    """Fetch cached or live news sentiment concurrently within a bounded time budget."""
    out = {}
    missing = []
    for s in symbols:
        hit = cache.get(f"news:{s}")
        if hit is not None:
            out[s] = hit.get("aggregate", {"score": 0.0, "count": 0, "label": "neutral"})
        else:
            missing.append(s)
    if missing:
        ordered = [s for s in PILOT_UNIVERSE if s in missing] + [s for s in missing if s not in PILOT_UNIVERSE]
        pool = ThreadPoolExecutor(max_workers=12)
        futs = {pool.submit(news.fetch_headlines, s, 6): s for s in ordered}
        done, not_done = wait(futs.keys(), timeout=timeout_sec)
        for fut in done:
            sym = futs[fut]
            try:
                out[sym] = fut.result().get("aggregate", {"score": 0.0, "count": 0, "label": "neutral"})
            except Exception:
                out[sym] = {"score": 0.0, "count": 0, "label": "neutral"}
        for fut in not_done:
            fut.cancel()
        pool.shutdown(wait=False)
    for s in symbols:
        out.setdefault(s, {"score": 0.0, "count": 0, "label": "neutral"})
    return out


def scan_universe(horizon: int = 20):
    """Batch-score all coverage stocks with the unified 3-module Fused Signal and news sentiment."""
    import numpy as np
    from research.fusion import compute_fused_signal, universe_baseline

    fc = get_forecaster()
    if not fc.ready:
        raise ArtifactsMissing("Models are not trained yet.")
    h = horizon if horizon in (5, 20, 60) else 20
    as_of = fc.as_of().strftime("%Y-%m-%d")
    cache_key = f"arvia_screener_v3_{as_of}_{h}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    all_syms = sorted(STOCKS)
    preds = fc.predict_many(all_syms, horizons=(h,))
    ub = universe_baseline(fc, h)
    sentiments = _fetch_sentiment_batch(all_syms)
    panel = fc.panel()
    last_rows = panel.groupby("Ticker").last()

    rows = []
    for sym, data in preds.items():
        ens = data.get(h, {}).get("Ensemble")
        meta = data.get("_meta", {})
        if not ens or not meta:
            continue
        p_up = ens["probUp"]
        dl_probs = [v["probUp"] for k, v in data[h].items() if k not in ("Ensemble", "LightGBM", "XGBoost")]
        dl_mean = sum(dl_probs) / len(dl_probs) if dl_probs else p_up
        sent = sentiments.get(sym, {"score": 0.0, "count": 0, "label": "neutral"})
        sent_score = float(sent.get("score") or 0.0)
        sent_count = int(sent.get("count") or 0)
        prow = last_rows.loc[sym] if sym in last_rows.index else None
        rel20 = float(prow.get("Rel_Ret_20", 0.0)) * 100 if prow is not None and not np.isnan(prow.get("Rel_Ret_20", 0.0)) else 0.0
        sec_rel = float(prow.get("Sec_Rel_Ret_20", 0.0)) * 100 if prow is not None and not np.isnan(prow.get("Sec_Rel_Ret_20", 0.0)) else 0.0

        fused = compute_fused_signal(
            p_model=p_up,
            dl_mean=dl_mean,
            rel20=rel20,
            sec_rel=sec_rel,
            sent_score=sent_score,
            sent_count=sent_count,
            med_ens=ub["med_ens"],
            med_dl=ub["med_dl"],
        )

        hvol = ens["volatility"] / 100.0
        center = ens["pricePred"]
        lo = round(center * math.exp(-1.2816 * hvol), 0)
        hi = round(center * math.exp(1.2816 * hvol), 0)
        vol_ann = ens["volatilityAnnual"]
        risk = "High" if vol_ann > 35 else ("Moderate" if vol_ann > 22 else "Calm")
        rows.append({
            "symbol": sym,
            "name": company_name(sym),
            "sector": sector_of(sym),
            "close": round(meta["close"], 2),
            "asOf": meta["asOf"],
            "probUp": p_up,
            "probPct": round(p_up * 100),
            "gaugePct": fused["gauge_pct"],
            "tier": fused["signal_tier"],
            "signalLabel": fused["signal_label"],
            "modelsUp": ens.get("modelsUp", 0),
            "modelsTotal": ens.get("modelsTotal", 0),
            "highConviction": ens["highConviction"],
            "agreement": ens.get("agreement", 0),
            "priceReturn": ens["priceReturn"],
            "rangeLow": lo,
            "rangeHigh": hi,
            "volatilityAnnual": vol_ann,
            "riskLevel": risk,
            "sentiment": {
                "label": sent.get("label", "neutral") if sent_count else "no news",
                "score": round(sent_score, 2),
                "count": sent_count,
            },
        })

    rows.sort(key=lambda r: (r["gaugePct"], r["probUp"]), reverse=True)
    total = len(rows)
    for idx, r in enumerate(rows):
        r["rankPct"] = round(100 * (total - 1 - idx) / max(total - 1, 1)) if total > 1 else 50

    result = {"asOf": as_of, "horizon": h, "rows": rows}
    cache.set(cache_key, result, 1800)
    return result


@api_login_required
def screener_api(request):
    try:
        h = int(request.GET.get("horizon", 20))
    except ValueError:
        h = 20
    try:
        return ok(scan_universe(h))
    except ArtifactsMissing as e:
        return err(str(e), 503)


@login_required
def screener(request):
    sectors = sorted({sector_of(s) for s in STOCKS})
    return render(request, "forecasting/screener.html", {"nav": "screener", "sectors": sectors})
