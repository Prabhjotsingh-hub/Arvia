from __future__ import annotations

import asyncio
import io
import json
import logging
import math
import re

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from core.api import api_login_required, body, err, ok
from forecasting.ml.inference import ArtifactsMissing, get_forecaster
from market import news, providers, services
from market.universe import DEFAULT_WATCHLIST, STOCKS, company_name, sector_of
from research.fusion import compute_fused_signal, universe_baseline

log = logging.getLogger("arvia.anchor")

SYSTEM_PROMPT = """You are Hana, the AI research anchor of ARVIA. The chat UI already renders an interactive chart and data table from ARVIA DATA right above your message, so DO NOT repeat every raw number or draw markdown tables.

Hard rules:
1. Use ONLY the facts in ARVIA DATA below. Never invent prices, dates or figures.
2. Never tell the user to buy, sell or hold, and never give personalised investment advice.
3. Reply in 2 to 3 short, crisp plain-English sentences (under 60 words total) covering only the main takeaway, confidence/conviction, and key risk — ideal for both quick reading and voice playback.
4. All prices are Indian NSE stocks in Indian Rupees (₹ / INR). ALWAYS use ₹ (e.g., ₹1,350) and NEVER use $ or USD.
"""


_NAME_INDEX = None


def _symbols_in(text: str) -> list[str]:
    global _NAME_INDEX
    if _NAME_INDEX is None:
        idx = {}
        for sym, (name, _) in STOCKS.items():
            idx[sym.lower()] = sym
            first = re.sub(r"[^a-z ]", "", name.lower()).split()
            if first and len(first[0]) > 3 and first[0] not in {"bank", "india", "indian", "state", "power", "tata", "adani", "bajaj"}:
                idx.setdefault(first[0], sym)
            idx[re.sub(r"\s+(ltd|limited)$", "", name.lower())] = sym
        idx.update({"tata motors": "TMPV", "tatamotors": "TMPV", "airtel": "BHARTIARTL", "sbi": "SBIN",
                    "hul": "HINDUNILVR", "l&t": "LT", "zomato": "ETERNAL", "kotak": "KOTAKBANK",
                    "maruti": "MARUTI", "infosys": "INFY", "reliance": "RELIANCE", "sun pharma": "SUNPHARMA"})
        _NAME_INDEX = idx
    t = text.lower()
    found = []
    for key, sym in sorted(_NAME_INDEX.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", t) and sym not in found:
            found.append(sym)
    return found[:3]


def build_context(question: str, focus: str | None = None, history_len: int = 1) -> dict:
    q_low = question.lower()
    is_discovery = bool(re.search(r"\b(which stock|best stock|top|buy|setups|recommend|ideas|strongest|screener)\b", q_low))
    is_market_q = bool(re.search(r"\b(market|nifty|sector|close brief|india vix)\b", q_low))
    is_followup_pronoun = bool(re.search(r"\b(it|its|this stock|that stock|risk|news)\b", q_low))
    wants_accuracy = bool(re.search(r"\b(accura|reliab|holdout|hold-out|backtest|track record|model)\b", q_low))
    wants_chart_kw = bool(re.search(r"\b(outlook|forecast|chart|graph|visual|brief|compare|vs|5d|20d|60d|horizon|target|range|strongest|top|market|sector|close)\b", q_low))

    ctx = {"market": None, "stocks": [], "accuracy": {}, "show_chart": False}
    syms = _symbols_in(question)
    if not syms:
        if is_discovery:
            try:
                from forecasting.views import scan_universe
                syms = [r["symbol"] for r in scan_universe(20).get("rows", [])[:3]]
            except Exception:
                syms = DEFAULT_WATCHLIST[:3]
        elif is_market_q:
            syms = []
        elif focus and focus in STOCKS and (history_len <= 1 or is_followup_pronoun):
            syms = [focus]
        elif re.search(r"\b(watchlist|stocks|portfolio|all)\b", q_low):
            syms = DEFAULT_WATCHLIST[:3]

    if not syms or is_market_q:
        try:
            cb = services.close_brief([])
            snap = services.market_snapshot()
            sectors = [
                {"name": s["name"].replace("NIFTY ", "").title(), "changePct": s["changePct"]}
                for s in snap if s["symbol"] not in ("NIFTY50", "INDIAVIX")
            ]
            ctx["market"] = {"asOf": cb["asOf"], "headline": cb["headline"], "sectors": sectors,
                             "indices": [{k: i[k] for k in ("name", "value", "changePct")} for i in cb["ticker"]]}
        except Exception as exc:
            log.info("market context unavailable: %s", exc)

    fc = get_forecaster()
    if syms and fc.ready:
        try:
            preds = fc.predict_many(syms, horizons=(5, 20, 60))
        except (ArtifactsMissing, providers.DataUnavailable):
            preds = {}
        panel = fc.panel()
        last_rows = panel.groupby("Ticker").last()
        ubs = {h: universe_baseline(fc, h) for h in (5, 20, 60)}
        for s in syms:
            if s not in preds:
                continue
            q = services.quote(s)
            try:
                nws = news.fetch_headlines(s, limit=4)
                agg = nws.get("aggregate", {})
                top_hl = nws["items"][0]["title"] if nws.get("items") else ""
                sent_info = {
                    "label": agg.get("label", "neutral") if agg.get("count") else "no news",
                    "score": round(float(agg.get("score", 0.0)), 2),
                    "count": int(agg.get("count", 0)),
                    "top_headline": top_hl,
                }
            except Exception:
                sent_info = {"label": "no news", "score": 0.0, "count": 0, "top_headline": ""}
            prow = last_rows.loc[s] if s in last_rows.index else None
            rel20 = float(prow.get("Rel_Ret_20", 0.0)) * 100 if prow is not None and not math.isnan(prow.get("Rel_Ret_20", 0.0)) else 0.0
            sec_rel = float(prow.get("Sec_Rel_Ret_20", 0.0)) * 100 if prow is not None and not math.isnan(prow.get("Sec_Rel_Ret_20", 0.0)) else 0.0
            entry = {"symbol": s, "name": company_name(s), "sector": sector_of(s), "close": q["price"],
                     "changePct": q["changePct"], "asOf": q["asOf"], "sentiment": sent_info, "forecasts": {}}
            for h in (5, 20, 60):
                e = preds[s][h].get("Ensemble")
                if e:
                    dls = [v["probUp"] for k, v in preds[s][h].items() if k not in ("Ensemble", "LightGBM", "XGBoost")]
                    dl_mean = sum(dls) / len(dls) if dls else e["probUp"]
                    fused = compute_fused_signal(
                        p_model=e["probUp"],
                        dl_mean=dl_mean,
                        rel20=rel20,
                        sec_rel=sec_rel,
                        sent_score=sent_info["score"],
                        sent_count=sent_info["count"],
                        med_ens=ubs[h]["med_ens"],
                        med_dl=ubs[h]["med_dl"],
                    )
                    hvol = e["volatility"] / 100.0
                    center = e["pricePred"]
                    entry["forecasts"][f"{h}d"] = {
                        "probability_higher": round(100 * e["probUp"], 1), "high_conviction": e["highConviction"],
                        "gauge_pct": fused["gauge_pct"], "signal_tier": fused["signal_tier"], "signal_label": fused["signal_label"],
                        "expected_return_pct": e["priceReturn"], "volatility_pct": e["volatility"],
                        "volatility_annual": e["volatilityAnnual"],
                        "central_price": center,
                        "price_low": round(center * math.exp(-1.2816 * hvol), 0),
                        "price_high": round(center * math.exp(1.2816 * hvol), 0),
                        "model_agreement_pct": e["agreement"]}
            ctx["stocks"].append(entry)

    if wants_accuracy and fc.ready:
        for h in ("5", "20", "60"):
            m = fc.metrics.get("Ensemble", {}).get(h)
            if m:
                ctx["accuracy"][f"{h}d"] = {"holdout_accuracy_pct": round(100 * m["accuracy"], 1),
                                            "high_conviction_accuracy_pct": round(100 * (m.get("high_conf_accuracy") or 0), 1),
                                            "holdout_period": f"{fc.meta['splits']['test_start']} to {fc.meta['labelled_end']}"}

    ctx["show_chart"] = bool(
        len(ctx["stocks"]) >= 2
        or is_discovery
        or (not ctx["stocks"] and ctx["market"] and is_market_q)
        or (len(ctx["stocks"]) == 1 and (history_len <= 1 or wants_chart_kw))
    )
    return ctx


def context_text(ctx: dict) -> str:
    slim = {k: v for k, v in ctx.items() if k != "show_chart" and v}
    return "ARVIA DATA (authoritative, JSON):\n" + json.dumps(slim, indent=1, default=str)


def offline_answer(question: str, ctx: dict) -> str:
    if ctx["stocks"]:
        parts = []
        for s in ctx["stocks"][:2]:
            f20 = s["forecasts"].get("20d", {})
            if f20:
                conv = "high conviction" if f20["high_conviction"] else "low hold-out edge"
                sent = s.get("sentiment", {})
                sent_txt = f" News mood is {sent['label']} ({sent['count']} headlines)." if sent.get("count") else ""
                parts.append(
                    f"{s['symbol']} has a {f20['signal_label'].lower()} (fused score {f20['gauge_pct']}/100, {conv}) over 20 days, "
                    f"with a likely ₹{f20['price_low']:,.0f}–₹{f20['price_high']:,.0f} range.{sent_txt}"
                )
        parts.append("Check the visual summary above for 5D/20D/60D odds and risk levels (educational only, not advice).")
        return " ".join(parts)
    if ctx["market"]:
        return f"{ctx['market']['headline']} Ask about any tracked NSE stock for a quick visual forecast."
    return "Market data is unavailable right now — please try again shortly."


def _ndjson(text: str, chunk_words=6):
    words = text.split(" ")
    for i in range(0, len(words), chunk_words):
        piece = " ".join(words[i:i + chunk_words]) + (" " if i + chunk_words < len(words) else "")
        yield json.dumps({"message": {"role": "assistant", "content": piece}, "done": False}) + "\n"
    yield json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "mode": "offline"}) + "\n"


@login_required
def anchor_page(request):
    return render(request, "anchor/anchor.html", {"nav": "anchor", "ollama_model": settings.OLLAMA_MODEL,
                                                  "focus": request.GET.get("symbol", "")})


@api_login_required
def context_api(request):
    return ok(build_context(request.GET.get("q", ""), request.GET.get("symbol")))


@api_login_required
@require_POST
def chat_api(request):
    data = body(request)
    all_msgs = [m for m in data.get("messages", []) if m.get("role") in ("user", "assistant")]
    messages = all_msgs[-4:]
    if not messages or messages[-1]["role"] != "user":
        return err("messages must end with a user message")
    question = messages[-1]["content"][:2000]
    ctx = build_context(question, data.get("symbol"), history_len=len(all_msgs))
    model = data.get("model") or settings.OLLAMA_MODEL
    payload = {"model": model, "stream": True,
               "options": {"temperature": 0.3},
               "messages": [{"role": "system", "content": SYSTEM_PROMPT + "\n" + context_text(ctx)}] + messages}

    def stream():
        yield json.dumps({"context": ctx}, default=str) + "\n"
        try:
            with requests.post(f"{settings.OLLAMA_URL.rstrip('/')}/api/chat", json=payload, stream=True,
                               timeout=(3, 120)) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"Ollama HTTP {r.status_code}: {r.text[:200]}")
                for line in r.iter_lines():
                    if line:
                        txt = line.decode()
                        if "$" in txt:
                            try:
                                obj = json.loads(txt)
                                msg = obj.get("message")
                                if msg and isinstance(msg.get("content"), str):
                                    msg["content"] = re.sub(r"\$(?=\s*\d)", "₹", msg["content"])
                                    txt = json.dumps(obj)
                            except Exception:
                                pass
                        yield txt + "\n"
        except Exception as exc:
            log.info("Ollama unavailable (%s) — offline answer", exc)
            yield from _ndjson(offline_answer(question, ctx))

    resp = StreamingHttpResponse(stream(), content_type="application/x-ndjson")
    resp["X-Accel-Buffering"] = "no"
    resp["Cache-Control"] = "no-cache"
    return resp


@api_login_required
@require_POST
def tts_api(request):
    text = (body(request).get("text") or "").strip()[:1500]
    if not text:
        return err("no text")
    try:
        import edge_tts
    except ImportError:
        return err("edge-tts not installed; browser voice will be used", 503)

    async def synth():
        com = edge_tts.Communicate(text, body(request).get("voice") or settings.ANCHOR_TTS_VOICE)
        buf = io.BytesIO()
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                buf.write(chunk["data"])
        return buf.getvalue()

    try:
        audio = asyncio.run(synth())
    except Exception as exc:
        return err(f"TTS failed: {exc}", 503)
    if not audio:
        return err("TTS produced no audio", 503)
    return HttpResponse(audio, content_type="audio/mpeg")


@api_login_required
def ollama_status(request):
    try:
        r = requests.get(f"{settings.OLLAMA_URL.rstrip('/')}/api/tags", timeout=2)
        models = [m.get("name") for m in r.json().get("models", [])]
        return ok({"online": True, "models": models, "configured": settings.OLLAMA_MODEL})
    except Exception:
        return ok({"online": False, "models": [], "configured": settings.OLLAMA_MODEL})
