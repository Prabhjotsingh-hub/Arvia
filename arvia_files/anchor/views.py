from __future__ import annotations

import asyncio
import io
import json
import logging
import re

import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from core.api import api_login_required, body, err, ok
from forecasting.ml.inference import ArtifactsMissing, get_forecaster
from market import providers, services
from market.universe import DEFAULT_WATCHLIST, STOCKS, company_name

log = logging.getLogger("arvia.anchor")

SYSTEM_PROMPT = """You are Hana, the AI research anchor of ARVIA — a B2B financial research and
decision-support platform used by licensed analysts at small and medium Indian
research desks. Speak clearly and concisely like a market-close news anchor.

Hard rules:
1. Use ONLY the numbers in the ARVIA DATA block below. Never invent prices, dates or figures.
   If something is not in the data, say you don't have it.
2. Never tell the user to buy, sell or hold, and never give personalised investment advice.
   Describe model outputs as statistical estimates with their confidence and historical accuracy.
3. When you mention a forecast, also mention its confidence and that it can be wrong.
4. Keep answers under 150 words unless asked for detail. Use plain English, no tables.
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


def build_context(question: str, focus: str | None = None) -> dict:
    ctx = {"market": None, "stocks": [], "accuracy": {}}
    try:
        cb = services.close_brief([])
        ctx["market"] = {"asOf": cb["asOf"], "headline": cb["headline"],
                         "indices": [{k: i[k] for k in ("name", "value", "changePct")} for i in cb["ticker"]]}
    except Exception as exc:
        log.info("market context unavailable: %s", exc)
    syms = _symbols_in(question)
    if focus and focus in STOCKS and focus not in syms:
        syms.append(focus)
    if not syms and re.search(r"\b(watchlist|stocks|portfolio|all)\b", question.lower()):
        syms = DEFAULT_WATCHLIST[:4]
    fc = get_forecaster()
    if syms and fc.ready:
        try:
            preds = fc.predict_many(syms, horizons=(5, 20, 60))
        except (ArtifactsMissing, providers.DataUnavailable):
            preds = {}
        for s in syms:
            if s not in preds:
                continue
            q = services.quote(s)
            entry = {"symbol": s, "name": company_name(s), "close": q["price"], "changePct": q["changePct"],
                     "asOf": q["asOf"], "ret1m": q["ret1m"], "ret1y": q["ret1y"], "forecasts": {}}
            for h in (5, 20, 60):
                e = preds[s][h].get("Ensemble")
                if e:
                    entry["forecasts"][f"{h}d"] = {
                        "probability_higher": round(100 * e["probUp"], 1), "high_conviction": e["highConviction"],
                        "expected_return_pct": e["priceReturn"], "volatility_pct": e["volatility"],
                        "central_price": e["pricePred"], "model_agreement_pct": e["agreement"]}
            ctx["stocks"].append(entry)
    for h in ("5", "20", "60"):
        m = fc.metrics.get("Ensemble", {}).get(h) if fc.ready else None
        if m:
            ctx["accuracy"][f"{h}d"] = {"holdout_accuracy_pct": round(100 * m["accuracy"], 1),
                                        "high_conviction_accuracy_pct": round(100 * (m.get("high_conf_accuracy") or 0), 1),
                                        "holdout_period": f"{fc.meta['splits']['test_start']} to {fc.meta['labelled_end']}",
                                        "directional_skill_validated": bool(m.get("auc", 0) >= 0.52 and (m.get("high_conf_accuracy") or 0) > m.get("baseline_accuracy", 1))}
    return ctx


def context_text(ctx: dict) -> str:
    return "ARVIA DATA (authoritative, JSON):\n" + json.dumps(ctx, indent=1, default=str)


def offline_answer(question: str, ctx: dict) -> str:
    parts = []
    if ctx["stocks"]:
        for s in ctx["stocks"]:
            f20 = s["forecasts"].get("20d", {})
            line = (f"{s['name']} closed at ₹{s['close']:,.2f} ({s['changePct']:+.2f}%) on {s['asOf']}.")
            if f20:
                p = f20["probability_higher"]
                lean = "slightly higher" if p >= 50 else "slightly lower"
                conv = "a high-conviction" if f20["high_conviction"] else "a low-conviction"
                line += (f" Over the next 20 trading days the model ensemble leans {lean} — {conv} estimate with "
                         f"a {p:.0f}% probability of a higher close, a central price near ₹{f20['central_price']:,.0f} "
                         f"and roughly ±{f20['volatility_pct']:.1f}% volatility. {f20['model_agreement_pct']:.0f}% of models agree.")
            parts.append(line)
        acc = ctx["accuracy"].get("20d")
        if acc:
            parts.append(f"For context, on the {acc['holdout_period']} hold-out these 20-day calls were right "
                         f"{acc['holdout_accuracy_pct']}% of the time overall and {acc['high_conviction_accuracy_pct']}% "
                         f"when conviction was high — so treat them as one input, not a conclusion.")
    elif ctx["market"]:
        parts.append(ctx["market"]["headline"] or "Market data is loaded.")
        parts.append("Ask me about any covered stock — for example “How does TCS look over 20 days?”.")
    else:
        parts.append("I couldn't reach market data just now.")
    parts.append("This is research support, not investment advice.")
    return " ".join(parts)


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
    messages = [m for m in data.get("messages", []) if m.get("role") in ("user", "assistant")][-10:]
    if not messages or messages[-1]["role"] != "user":
        return err("messages must end with a user message")
    question = messages[-1]["content"][:2000]
    ctx = build_context(question, data.get("symbol"))
    model = data.get("model") or settings.OLLAMA_MODEL
    payload = {"model": model, "stream": True,
               "options": {"temperature": 0.3},
               "messages": [{"role": "system", "content": SYSTEM_PROMPT + "\n" + context_text(ctx)}] + messages}

    def stream():
        try:
            with requests.post(f"{settings.OLLAMA_URL.rstrip('/')}/api/chat", json=payload, stream=True,
                               timeout=(3, 120)) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"Ollama HTTP {r.status_code}: {r.text[:200]}")
                for line in r.iter_lines():
                    if line:
                        yield line.decode() + "\n"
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
