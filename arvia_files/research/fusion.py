from __future__ import annotations

import logging

import numpy as np
from django.conf import settings
from django.utils import timezone

from forecasting.ml.inference import get_forecaster
from market import news, providers, services
from market.universe import company_name, normalise_symbol, sector_of

from . import correlation

log = logging.getLogger("arvia.research")

SENTIMENT_MAX_SHIFT = 0.03
REGIMES = {0: "low-volatility (calm)", 1: "normal", 2: "high-volatility (stressed)"}


def _pct(x, d=1):
    return f"{x:+.{d}f}%"


def build_brief(symbol: str, horizon: int = 20, include_news: bool = True) -> dict:
    sym = normalise_symbol(symbol)
    fc = get_forecaster()
    preds = fc.predict_many([sym], horizons=(horizon,))
    if sym not in preds:
        raise providers.DataUnavailable(f"Not enough history to analyse {sym}.")
    P = preds[sym][horizon]
    meta = preds[sym]["_meta"]
    ens = P["Ensemble"]
    q = services.quote(sym)
    panel_row = fc.panel()
    row = panel_row[panel_row["Ticker"] == sym].iloc[-1]
    metrics = fc.metrics.get("Ensemble", {}).get(str(horizon), {})

    p_model = ens["probUp"]
    high_conv = ens["highConviction"]

    nws = news.fetch_headlines(sym) if include_news else {"status": "skipped", "items": [], "aggregate": {"score": 0, "count": 0, "label": "unavailable"}}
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
    hvol = ens["volatility"] / 100
    center = ens["pricePred"]
    lo, hi = center * np.exp(-1.2816 * hvol), center * np.exp(1.2816 * hvol)

    reasoning = []
    bias_word = {"positive": "upward", "negative": "downward"}[direction]
    reasoning.append(
        f"{ens['modelsUp'] if direction == 'positive' else ens['modelsTotal'] - ens['modelsUp']} of "
        f"{ens['modelsTotal']} models lean {bias_word}; the validation-weighted, calibrated ensemble puts the "
        f"probability of a higher close in {horizon} trading days at {100 * p_model:.1f}%.")
    exp = fc.explain(sym, horizon)
    if exp:
        for f in exp["supporting"][:3]:
            reasoning.append(f"Supports an upward bias: {f['label']} ({f['value']}).")
        for f in exp["opposing"][:3]:
            reasoning.append(f"Weighs against an upward bias: {f['label']} ({f['value']}).")
    reasoning.append(f"1-month performance relative to NIFTY 50: {_pct(rel20)}; relative to its sector index: {_pct(sec_rel)}.")
    reasoning.append(f"Market regime is {REGIMES[regime]}; NIFTY 50 is {_pct(mkt_trend)} versus its 200-day average.")
    if agg.get("count"):
        reasoning.append(f"News sentiment over {agg['count']} recent headlines is {agg['label']} "
                         f"(score {agg['score']:+.2f}), shifting the fused probability by {100 * shift:+.1f} pp.")
    else:
        reasoning.append("No news feed was available, so the sentiment module carries zero weight in this brief.")
    tr = fc.track_record(sym, horizon)
    if tr:
        extra = (f"; {100 * tr['high_conf_accuracy']:.1f}% on its {tr['high_conf_n']} high-conviction calls"
                 if tr.get("high_conf_accuracy") is not None else "")
        reasoning.append(f"Stock-specific track record: on {tr['n']} hold-out days ({tr['from']} → {tr['to']}) the "
                         f"ensemble's {horizon}-day direction for {sym} was right {100 * tr['accuracy']:.1f}% of the time{extra}.")
    if hist_acc:
        reasoning.append(f"On the untouched 2024–{meta['asOf'][:4]} hold-out, ensemble {horizon}-day calls at this "
                         f"conviction level were directionally right {100 * hist_acc:.1f}% of the time.")

    risks = []
    if not gate_ok and metrics:
        risks.append({"level": "high", "title": "Model-risk gate",
                      "detail": f"{horizon}-day directional calls did not show skill on the 2024+ hold-out (AUC "
                                f"{metrics.get('auc', 0):.3f}; high-conviction accuracy "
                                f"{100 * (metrics.get('high_conf_accuracy') or 0):.1f}% vs a {100 * metrics.get('baseline_accuracy', 0):.1f}% "
                                "base rate), so the direction is shown for transparency only and cannot set the view. "
                                "Use the volatility range."})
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
        risks.append({"level": "low", "title": "Concentration",
                      "detail": f"Moves closely with {m['symbol']} (ρ = {m['corr']:.2f}); holding both adds little diversification."})
    stale_days = (np.datetime64(timezone.localdate()) - np.datetime64(meta["asOf"])).astype(int)
    if stale_days > 5:
        risks.append({"level": "medium", "title": "Data staleness",
                      "detail": f"Latest market data is from {meta['asOf']} ({stale_days} days old)."})
    risks.append({"level": "low", "title": "Model risk",
                  "detail": "Forecasts come from statistical patterns in past prices; earnings, policy or "
                            "corporate events not in the data can dominate outcomes."})

    atr = float(row.get("ATR_pct", 0.02)) * close
    mitigations = [
        f"Size any exposure so that a one-sigma {horizon}-day move (≈₹{close * hvol:,.0f} per share) fits the mandate's risk budget.",
        f"Use review levels rather than fixed targets: re-examine the thesis if price closes beyond "
        f"₹{close - 2 * atr:,.0f} / ₹{close + 2 * atr:,.0f} (±2× ATR).",
    ]
    if pr.get("least_correlated"):
        names = ", ".join(f"{p['symbol']} (ρ {p['corr']:.2f})" for p in pr["least_correlated"][:2])
        mitigations.append(f"For portfolio-level diversification, the least-correlated pilot names are {names}.")
    if pr.get("beta"):
        mitigations.append(f"Market risk can be neutralised with a beta-adjusted index hedge (β ≈ {pr['beta']:.2f}).")
    mitigations.append("Check scheduled corporate events (results, record dates) before acting — they are not modelled.")
    mitigations.append("A licensed analyst must review and approve this brief before it informs any client communication.")

    view_txt = {"positive": "a modest positive bias", "negative": "a modest negative bias",
                "neutral": "no statistically reliable directional edge"}[view]
    summary = (f"For {company_name(sym)} ({sym}) over the next {horizon} trading days, ARVIA's fused models show "
               f"{view_txt} (calibrated probability of a higher close {100 * p_fused:.1f}%, model agreement "
               f"{ens['agreement']:.0f}%). Central estimate ₹{center:,.2f} ({ens['priceReturn']:+.2f}%), "
               f"80% range ₹{lo:,.0f} – ₹{hi:,.0f}.")

    return {
        "symbol": sym, "company": company_name(sym), "sector": sector_of(sym), "horizon": horizon,
        "as_of": meta["asOf"], "last_close": close, "quote": q,
        "view": view, "direction": direction, "probability_up": round(p_fused, 4),
        "probability_model": round(p_model, 4), "confidence": confidence,
        "model_agreement": ens["agreement"], "module_agreement": module_agreement,
        "high_conviction": high_conv, "historical_accuracy": hist_acc, "direction_validated": gate_ok,
        "expected_return": ens["priceReturn"], "expected_volatility": ens["volatility"],
        "volatility_annual": vol_annual, "reference_price": round(center, 2),
        "range_low": round(float(lo), 2), "range_high": round(float(hi), 2),
        "summary": summary, "reasoning": reasoning, "risks": risks, "mitigations": mitigations,
        "signals": {
            "forecast": {"p_up": p_model, "high_conviction": high_conv, "agreement": ens["agreement"]},
            "sentiment": {**agg, "shift_pp": round(100 * shift, 2), "status": nws.get("status"),
                          "headlines": nws.get("items", [])[:6]},
            "relation": {"regime": REGIMES[regime], "rel_ret_20": round(rel20, 2), "sector_rel_20": round(sec_rel, 2),
                         "market_vs_200dma": round(mkt_trend, 2), **pr},
            "module_votes": module_votes,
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
