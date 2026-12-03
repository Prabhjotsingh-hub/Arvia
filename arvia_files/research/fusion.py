from __future__ import annotations

import logging
import os
import re

import numpy as np
import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from forecasting.ml.inference import get_forecaster
from market import news, providers, services
from market.universe import STOCKS, company_name, normalise_symbol, sector_of

from . import correlation

log = logging.getLogger("arvia.research")

SENTIMENT_MAX_SHIFT = 0.03
REGIMES = {0: "low-volatility (calm)", 1: "normal", 2: "high-volatility (stressed)"}
TRAINED_HORIZONS = (5, 20, 60)


def _anchor_horizon(h: int) -> int:
    if h in TRAINED_HORIZONS:
        return h
    return 5 if h <= 12 else (20 if h <= 40 else 60)


def _signal_tier(p_fused: float) -> tuple[str, str]:
    if p_fused >= 0.62:
        return "bullish", "Bullish lean"
    if p_fused >= 0.54:
        return "mild_bullish", "Mild bullish lean"
    if p_fused >= 0.46:
        return "balanced", "Balanced / Range-bound"
    if p_fused >= 0.38:
        return "mild_bearish", "Mild bearish lean"
    return "bearish", "Bearish lean"


def universe_baseline(fc, horizon: int) -> dict:
    """Return cached median Ensemble and 7-DL-model upside probabilities across the universe."""
    h = _anchor_horizon(int(horizon))
    as_of = fc.as_of().strftime("%Y-%m-%d")
    key = f"arvia_ubase_{as_of}_{h}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    preds = fc.predict_many(sorted(STOCKS), horizons=(h,))
    ens_vals, dl_vals = [], []
    for data in preds.values():
        hd = data.get(h, {})
        if "Ensemble" in hd:
            ens_vals.append(hd["Ensemble"]["probUp"])
        dls = [v["probUp"] for k, v in hd.items() if k not in ("Ensemble", "LightGBM", "XGBoost")]
        if dls:
            dl_vals.append(sum(dls) / len(dls))
    out = {
        "med_ens": float(np.median(ens_vals)) if ens_vals else 0.5,
        "med_dl": float(np.median(dl_vals)) if dl_vals else 0.5,
    }
    cache.set(key, out, 3600)
    return out


def panel_relative_returns(last_rows, sym: str) -> tuple[float, float]:
    """Return NaN-safe 20-day relative returns (vs NIFTY 50, vs sector) in percentage points."""
    if last_rows is None or sym not in last_rows.index:
        return 0.0, 0.0
    prow = last_rows.loc[sym]
    r20 = prow.get("Rel_Ret_20", 0.0)
    s20 = prow.get("Sec_Rel_Ret_20", 0.0)
    rel20 = float(r20) * 100.0 if not np.isnan(r20) else 0.0
    sec_rel = float(s20) * 100.0 if not np.isnan(s20) else 0.0
    return rel20, sec_rel


def compute_fused_signal(
    p_model: float,
    dl_mean: float,
    rel20: float,
    sec_rel: float,
    sent_score: float,
    sent_count: int,
    med_ens: float,
    med_dl: float,
) -> dict:
    """Combine relative forecast, market/sector trend, and news sentiment into a 0-100 fused score."""
    forecast_pts = round(float(np.clip((p_model - med_ens) * 260.0 + (dl_mean - med_dl) * 60.0, -24.0, 24.0)), 1)
    trend_pts = round(float(np.clip(rel20 * 1.8 + sec_rel * 1.2, -18.0, 18.0)), 1)
    s_weight = min(1.0, max(0, int(sent_count or 0)) / 5.0)
    news_pts = round(float(np.clip(float(sent_score or 0.0) * s_weight * 14.0, -14.0, 14.0)), 1)
    gauge_pct = int(round(np.clip(50.0 + forecast_pts + trend_pts + news_pts, 8.0, 92.0)))
    tier, label = _signal_tier(gauge_pct / 100.0)
    return {
        "gauge_pct": gauge_pct,
        "signal_tier": tier,
        "signal_label": label,
        "components": {
            "forecast_pts": forecast_pts,
            "trend_pts": trend_pts,
            "news_pts": news_pts,
        },
    }


def _polish_summary_with_ollama(
    *,
    sym: str,
    company: str,
    horizon: int,
    as_of: str,
    view: str,
    p_fused: float,
    agreement: float,
    price_return: float,
    lo: float,
    hi: float,
    vol_annual: float,
    news_label: str,
    news_count: int,
    fallback: str,
) -> tuple[str, str]:
    """Rewrite the brief summary into 2 plain-English sentences using a small local Ollama model."""
    safe_view = re.sub(r"[^A-Za-z0-9_.-]+", "_", view)
    cache_key = f"arvia:brief_summary:{sym}:{horizon}:{as_of}:{safe_view}:{round(p_fused, 3)}"
    cached = cache.get(cache_key)
    if cached:
        return cached, "llm"

    model = getattr(settings, "OLLAMA_SUMMARY_MODEL", None) or os.environ.get("OLLAMA_SUMMARY_MODEL", "qwen2.5:1.5b")
    url = getattr(settings, "OLLAMA_URL", "http://localhost:11434").rstrip("/")
    ret_txt = "flat near current levels" if abs(price_return) < 0.05 else f"{price_return:+.1f}%"
    news_txt = f"{news_label} ({news_count} headlines)" if news_count else "no recent news"
    prompt = (
        f"Rewrite these stock prediction facts into exactly 2 short, clear sentences for an everyday investor. "
        f"Clearly state the prediction, the confidence level, and the likely ₹ price range. "
        f"Do not give buy/sell advice and do not use technical jargon.\n"
        f"Stock: {company} ({sym}), Horizon: {horizon} trading days, Prediction: {view}, "
        f"Confidence: {100 * p_fused:.0f}%, Model agreement: {agreement:.0f}%, "
        f"Expected move: {ret_txt}, Likely 80% range: ₹{lo:,.0f} to ₹{hi:,.0f}, "
        f"Annual volatility: {vol_annual:.0f}%, News mood: {news_txt}."
    )
    try:
        r = requests.post(
            f"{url}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.2, "num_predict": 110},
            },
            timeout=4,
        )
        if r.status_code == 200:
            text = (r.json().get("response") or "").strip().strip('"')
            if text and len(text) > 20:
                cache.set(cache_key, text, 6 * 3600)
                return text, "llm"
    except Exception as exc:
        log.debug("Ollama summary polish skipped (%s)", exc)
    return fallback, "template"


def _pct(x, d=1):
    return f"{x:+.{d}f}%"


def build_brief(symbol: str, horizon: int = 20, include_news: bool = True) -> dict:
    horizon = max(1, min(120, int(horizon)))
    anchor_h = _anchor_horizon(horizon)
    custom_horizon = horizon not in TRAINED_HORIZONS
    sym = normalise_symbol(symbol)
    fc = get_forecaster()
    preds = fc.predict_many([sym], horizons=(anchor_h,))
    if sym not in preds:
        raise providers.DataUnavailable(f"Not enough history to analyse {sym}.")
    P = preds[sym][anchor_h]
    meta = preds[sym]["_meta"]
    ens = P["Ensemble"]
    q = services.quote(sym)
    panel_row = fc.panel()
    row = panel_row[panel_row["Ticker"] == sym].iloc[-1]
    metrics = fc.metrics.get("Ensemble", {}).get(str(anchor_h), {})

    p_model = ens["probUp"]
    high_conv = ens["highConviction"]

    nws = (
        news.fetch_headlines(sym)
        if include_news
        else {"status": "skipped", "items": [], "aggregate": {"score": 0, "count": 0, "label": "unavailable"}}
    )
    agg = nws["aggregate"]
    s_weight = min(1.0, agg.get("count", 0) / 5.0)
    shift = SENTIMENT_MAX_SHIFT * agg.get("score", 0.0) * s_weight
    p_fused = float(np.clip(p_model + shift, 0.02, 0.98))

    pr = correlation.peers(sym)
    regime = int(row.get("Regime", 1)) if not np.isnan(row.get("Regime", np.nan)) else 1
    rel20 = float(row.get("Rel_Ret_20", 0.0)) * 100
    sec_rel = float(row.get("Sec_Rel_Ret_20", 0.0)) * 100
    mkt_trend = float(row.get("Mkt_MA_dist_200", 0.0)) * 100

    direction = "positive" if p_fused >= 0.5 else "negative"
    gate_ok = bool(metrics) and metrics.get("auc", 0) >= 0.52 and \
        (metrics.get("high_conf_accuracy") or 0) > metrics.get("baseline_accuracy", 1)
    view = direction if (high_conv and gate_ok) else "neutral"
    confidence = round(100 * max(p_fused, 1 - p_fused), 1)
    hist_acc = metrics.get("high_conf_accuracy") if high_conv else metrics.get("accuracy")

    module_votes = {
        "forecast": 1 if p_model >= 0.5 else -1,
        "sentiment": (1 if agg["score"] > 0.1 else -1 if agg["score"] < -0.1 else 0) if agg.get("count") else 0,
        "relative_strength": 1 if rel20 > 1 else -1 if rel20 < -1 else 0,
    }
    signed = [v for v in module_votes.values() if v != 0]
    module_agreement = round(100 * sum(1 for v in signed if v == module_votes["forecast"]) / max(len(signed), 1))

    close = meta["close"]
    scale_t = horizon / anchor_h
    exp_ret_val = round(ens["priceReturn"] * scale_t, 2) if custom_horizon else ens["priceReturn"]
    exp_vol_val = round(ens["volatility"] * float(np.sqrt(scale_t)), 2) if custom_horizon else ens["volatility"]
    hvol = exp_vol_val / 100
    if custom_horizon:
        ratio = max(ens["pricePred"], 1e-6) / max(close, 1e-6)
        center = float(close * (ratio ** scale_t))
    else:
        center = ens["pricePred"]
    lo, hi = center * np.exp(-1.2816 * hvol), center * np.exp(1.2816 * hvol)
    dl_probs = [v["probUp"] for k, v in P.items() if k not in ("Ensemble", "LightGBM", "XGBoost")]
    dl_mean = sum(dl_probs) / len(dl_probs) if dl_probs else p_model
    ub = universe_baseline(fc, anchor_h)
    fused = compute_fused_signal(
        p_model=p_model,
        dl_mean=dl_mean,
        rel20=rel20,
        sec_rel=sec_rel,
        sent_score=agg.get("score", 0.0),
        sent_count=agg.get("count", 0),
        med_ens=ub["med_ens"],
        med_dl=ub["med_dl"],
    )
    gauge_pct = fused["gauge_pct"]
    signal_tier, signal_label = fused["signal_tier"], fused["signal_label"]
    edge_verified = bool(high_conv and gate_ok)
    custom_warning = (
        f"Custom {horizon}-day horizon is scaled from the nearest trained {anchor_h}-day model — "
        f"treat estimates beyond trained 5D/20D/60D horizons with extra caution."
        if custom_horizon else ""
    )

    reasoning = []
    bias_word = {"positive": "upward", "negative": "downward"}[direction]
    reasoning.append(
        f"{ens['modelsUp'] if direction == 'positive' else ens['modelsTotal'] - ens['modelsUp']} of "
        f"{ens['modelsTotal']} models lean {bias_word}; the validation-weighted, calibrated ensemble puts the "
        f"probability of a higher close in {anchor_h} trading days at {100 * p_model:.1f}%.")
    exp = fc.explain(sym, anchor_h)
    if exp:
        for f in exp["supporting"][:3]:
            reasoning.append(f"Supports an upward bias: {f['label']} ({f['value']}).")
        for f in exp["opposing"][:3]:
            reasoning.append(f"Weighs against an upward bias: {f['label']} ({f['value']}).")
    reasoning.append(
        f"1-month performance relative to NIFTY 50: {_pct(rel20)}; "
        f"relative to its sector index: {_pct(sec_rel)}."
    )
    reasoning.append(f"Market regime is {REGIMES[regime]}; NIFTY 50 is {_pct(mkt_trend)} versus its 200-day average.")
    if agg.get("count"):
        shift_note = f" (shifting the view by {100 * shift:+.1f} pp)" if abs(100 * shift) >= 0.1 else ""
        reasoning.append(f"News sentiment across {agg['count']} recent headlines is {agg['label']}{shift_note}.")
    else:
        reasoning.append("No recent headlines were available, so this brief relies purely on price and market data.")
    tr = fc.track_record(sym, anchor_h)
    if tr:
        extra = (f"; {100 * tr['high_conf_accuracy']:.1f}% on its {tr['high_conf_n']} high-conviction calls"
                 if tr.get("high_conf_accuracy") is not None else "")
        reasoning.append(
            f"Stock-specific track record: on {tr['n']} hold-out days ({tr['from']} → {tr['to']}) the "
            f"ensemble's {anchor_h}-day direction for {sym} was right {100 * tr['accuracy']:.1f}%{extra}."
        )
    if hist_acc:
        reasoning.append(f"On the untouched 2024–{meta['asOf'][:4]} hold-out, ensemble {anchor_h}-day calls at this "
                         f"conviction level were directionally right {100 * hist_acc:.1f}% of the time.")

    risks = []
    if custom_horizon:
        risks.append({"level": "medium", "title": "Custom horizon scaling", "detail": custom_warning})
    if not gate_ok and metrics:
        risks.append({
            "level": "high",
            "title": "Model-risk gate",
            "detail": (
                f"{horizon}-day directional calls did not show skill on the 2024+ hold-out (AUC "
                f"{metrics.get('auc', 0):.3f}; high-conviction accuracy "
                f"{100 * (metrics.get('high_conf_accuracy') or 0):.1f}% vs "
                f"{100 * metrics.get('baseline_accuracy', 0):.1f}% base rate), so use the volatility range."
            ),
        })
    vol_annual = ens["volatilityAnnual"]
    risks.append({"level": "high" if vol_annual > 35 else "medium" if vol_annual > 22 else "low",
                  "title": "Price volatility",
                  "detail": f"Forecast volatility is {vol_annual:.1f}% annualised (≈{ens['volatility']:.1f}% over "
                            f"{horizon} days); an 80% range for the close is ₹{lo:,.0f} – ₹{hi:,.0f}."})
    if not high_conv:
        risks.append({"level": "high", "title": "Weak statistical edge",
                      "detail": f"Ensemble confidence ({100 * max(p_model, 1 - p_model):.1f}%) is below the "
                                "high-conviction threshold learned on validation data — treat the direction as noise."})
    if ens["agreement"] < 67:
        risks.append({"level": "medium", "title": "Model disagreement",
                      "detail": f"Only {ens['agreement']:.0f}% of models agree on direction."})
    if regime == 2:
        risks.append({"level": "high", "title": "Stressed market regime",
                      "detail": "Market volatility is in the top 15% of the past year; correlations rise and "
                                "forecasts are less reliable in this regime."})
    if pr.get("beta") and pr["beta"] > 1.2:
        risks.append({"level": "medium", "title": "High market sensitivity",
                      "detail": f"Beta to NIFTY 50 is {pr['beta']:.2f}; a 1% index move has historically "
                                f"translated into ≈{pr['beta']:.1f}% for this stock."})
    if agg.get("count") and np.sign(agg["score"]) != np.sign(p_model - 0.5) and abs(agg["score"]) > 0.1:
        risks.append({"level": "medium", "title": "Sentiment conflicts with the forecast",
                      "detail": f"Headlines are {agg['label']} while the model bias is {direction}."})
    dd = float(row.get("Dist_52w_high", 0)) * 100
    if dd < -20:
        risks.append({"level": "medium", "title": "Deep drawdown",
                      "detail": f"The stock is {dd:.1f}% below its 52-week high; trend-following signals can whipsaw."})
    if pr.get("most_correlated") and pr["most_correlated"][0]["corr"] > 0.6:
        m = pr["most_correlated"][0]
        risks.append({
            "level": "low",
            "title": "Concentration",
            "detail": f"Moves closely with {m['symbol']} (ρ = {m['corr']:.2f}); holding both adds little diversification.",
        })
    stale_days = (np.datetime64(timezone.localdate()) - np.datetime64(meta["asOf"])).astype(int)
    if stale_days > 5:
        risks.append({"level": "medium", "title": "Data staleness",
                      "detail": f"Latest market data is from {meta['asOf']} ({stale_days} days old)."})
    risks.append({"level": "low", "title": "Model risk",
                  "detail": "Forecasts come from statistical patterns in past prices; earnings, policy or "
                            "corporate events not in the data can dominate outcomes."})

    atr = float(row.get("ATR_pct", 0.02)) * close
    mitigations = [
        (
            f"Size any exposure so a one-sigma {horizon}-day move (≈₹{close * hvol:,.0f}/share) "
            "fits the mandate's risk budget."
        ),
        (
            f"Use review levels rather than fixed targets: re-examine the thesis if price closes beyond "
            f"₹{close - 2 * atr:,.0f} / ₹{close + 2 * atr:,.0f} (±2× ATR)."
        ),
    ]
    if pr.get("least_correlated"):
        names = ", ".join(f"{p['symbol']} (ρ {p['corr']:.2f})" for p in pr["least_correlated"][:2])
        mitigations.append(f"For portfolio-level diversification, the least-correlated pilot names are {names}.")
    if pr.get("beta"):
        mitigations.append(f"Market risk can be neutralised with a beta-adjusted index hedge (β ≈ {pr['beta']:.2f}).")
    mitigations.append(
        "Check scheduled corporate events (results, record dates) before acting — they are not modelled."
    )
    mitigations.append(
        "A licensed analyst must review and approve this brief before it informs any client communication."
    )

    view_txt = {
        "positive": "a modest positive lean",
        "negative": "a modest negative lean",
        "neutral": "no clear directional edge — stay patient",
    }[view]
    move_txt = (
        f"Price is expected to stay roughly flat near ₹{center:,.0f}"
        if abs(exp_ret_val) < 0.05
        else f"Central estimate is ₹{center:,.0f} ({exp_ret_val:+.1f}%)"
    )
    fallback_summary = (
        f"ARVIA's {horizon}-day prediction for {company_name(sym)} ({sym}) is a {signal_label.lower()} "
        f"with {100 * p_fused:.0f}% model confidence ({ens['agreement']:.0f}% model agreement). "
        f"{move_txt}, with a likely 80% range of ₹{lo:,.0f} – ₹{hi:,.0f}."
    )
    summary, summary_source = _polish_summary_with_ollama(
        sym=sym,
        company=company_name(sym),
        horizon=horizon,
        as_of=meta["asOf"],
        view=signal_label,
        p_fused=p_fused,
        agreement=ens["agreement"],
        price_return=exp_ret_val,
        lo=float(lo),
        hi=float(hi),
        vol_annual=vol_annual,
        news_label=agg.get("label", "neutral"),
        news_count=agg.get("count", 0),
        fallback=fallback_summary,
    )

    return {
        "symbol": sym, "company": company_name(sym), "sector": sector_of(sym), "horizon": horizon,
        "custom_horizon": custom_horizon, "anchor_horizon": anchor_h, "custom_horizon_warning": custom_warning,
        "as_of": meta["asOf"], "last_close": close, "quote": q,
        "view": view, "signal_tier": signal_tier, "signal_label": signal_label, "gauge_pct": gauge_pct,
        "fused_components": fused["components"], "edge_verified": edge_verified,
        "direction": direction, "probability_up": round(p_fused, 4),
        "probability_model": round(p_model, 4), "confidence": confidence,
        "model_agreement": ens["agreement"], "module_agreement": module_agreement,
        "high_conviction": high_conv, "historical_accuracy": hist_acc, "direction_validated": gate_ok,
        "expected_return": exp_ret_val, "expected_volatility": exp_vol_val,
        "volatility_annual": vol_annual, "reference_price": round(center, 2),
        "range_low": round(float(lo), 2), "range_high": round(float(hi), 2),
        "summary": summary, "summary_source": summary_source,
        "reasoning": reasoning, "risks": risks, "mitigations": mitigations,
        "signals": {
            "forecast": {"p_up": p_model, "high_conviction": high_conv, "agreement": ens["agreement"]},
            "sentiment": {**agg, "shift_pp": round(100 * shift, 2), "status": nws.get("status"),
                          "headlines": nws.get("items", [])[:6]},
            "relation": {"regime": REGIMES[regime], "rel_ret_20": round(rel20, 2), "sector_rel_20": round(sec_rel, 2),
                         "market_vs_200dma": round(mkt_trend, 2), **pr},
            "module_votes": module_votes,
            "fused": fused,
        },
        "explanation": exp,
        "track_record": tr,
        "model_outputs": {k: v for k, v in P.items()},
        "model_version": f"arvia-{fc.meta.get('trained_at', '')[:10]}-data{fc.meta.get('labelled_end', '')}",
        "disclosure": settings.ARVIA_DISCLOSURE,
    }


def save_brief(data: dict, user) -> "ResearchBrief":
    from .models import ResearchBrief

    org = user.profile.organization
    fields = {k: data[k] for k in ("symbol", "company", "sector", "horizon", "as_of", "last_close", "view",
                                   "probability_up", "confidence", "model_agreement", "high_conviction",
                                   "expected_return", "reference_price", "range_low", "range_high", "summary",
                                   "reasoning", "risks", "mitigations", "signals", "model_outputs",
                                   "model_version", "disclosure")}
    fields["expected_volatility"] = data["expected_volatility"]
    return ResearchBrief.objects.create(organization=org, created_by=user, **fields)
