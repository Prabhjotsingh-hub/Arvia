from __future__ import annotations

import logging
import os
import re
from functools import lru_cache

log = logging.getLogger("arvia.market")

POSITIVE = {
    "beat", "beats", "beating", "surge", "surges", "surged", "soar", "soars", "soared", "jump", "jumps",
    "jumped", "rally", "rallies", "rallied", "gain", "gains", "gained", "rise", "rises", "rising", "rose",
    "climb", "climbs", "climbed", "record", "strong", "stronger", "robust", "growth", "grow", "grows",
    "grew", "profit", "profits", "profitable", "upgrade", "upgrades", "upgraded", "outperform",
    "outperforms", "bullish", "boost", "boosts", "boosted", "expand", "expands", "expansion", "win",
    "wins", "won", "award", "awarded", "order", "orders", "approval", "approved", "approves", "launch",
    "launches", "dividend", "bonus", "buyback", "optimistic", "positive", "improve", "improves",
    "improved", "improvement", "recover", "recovers", "recovery", "rebound", "rebounds", "upbeat",
    "highest", "high", "peak", "milestone", "partnership", "acquire", "acquires", "acquisition", "stake",
    "inflows", "accumulate", "overweight", "upside", "momentum", "resilient", "healthy", "exceed",
    "exceeds", "exceeded", "tops", "topped", "breakout", "favourable", "favorable", "steady", "margin",
}
NEGATIVE = {
    "miss", "misses", "missed", "fall", "falls", "fell", "falling", "drop", "drops", "dropped", "plunge",
    "plunges", "plunged", "slump", "slumps", "slumped", "tumble", "tumbles", "tumbled", "crash", "crashes",
    "crashed", "decline", "declines", "declined", "loss", "losses", "lose", "loses", "weak", "weaker",
    "weakness", "downgrade", "downgrades", "downgraded", "underperform", "underperforms", "bearish", "cut",
    "cuts", "slash", "slashes", "slashed", "probe", "investigation", "raid", "raids", "fraud", "penalty",
    "penalties", "fine", "fined", "lawsuit", "litigation", "ban", "banned", "default", "defaults",
    "downturn", "slowdown", "concern", "concerns", "worry", "worries", "risk", "risks", "pressure",
    "pressured", "sell-off", "selloff", "outflows", "lowest", "low", "warning", "warns", "warned",
    "resign", "resigns", "resigned", "exit", "exits", "delay", "delays", "delayed", "strike", "disruption",
    "volatile", "volatility", "uncertain", "uncertainty", "headwind", "headwinds", "pledge", "pledged",
    "underweight", "downside", "erode", "erodes", "eroded", "shrink", "shrinks", "shrank", "write-off",
    "impairment", "sebi notice", "notice", "scam", "allegation", "allegations", "hindenburg", "short",
}
PHRASES = {
    "guidance cut": -2.0, "cuts guidance": -2.0, "lowers guidance": -2.0, "raises guidance": 2.0,
    "beats estimates": 2.0, "misses estimates": -2.0, "below estimates": -1.5, "above estimates": 1.5,
    "target price raised": 1.5, "target raised": 1.5, "target cut": -1.5, "price target cut": -1.5,
    "record high": 1.5, "52-week high": 1.0, "52-week low": -1.0, "all-time high": 1.5,
    "order win": 1.5, "bags order": 1.5, "wins order": 1.5, "stake sale": -0.8, "block deal": -0.3,
    "net profit rises": 2.0, "net profit falls": -2.0, "profit rises": 1.5, "profit falls": -1.5,
    "profit jumps": 2.0, "profit drops": -2.0, "margin expansion": 1.5, "margin pressure": -1.5,
    "rating upgrade": 1.5, "rating downgrade": -1.5, "fii selling": -1.0, "fii buying": 1.0,
    "upper circuit": 1.5, "lower circuit": -1.5, "show cause": -1.5, "tax demand": -1.2,
}
NEGATORS = {"not", "no", "never", "without", "fails", "failed", "unable", "neither", "nor", "despite"}
INTENSIFIERS = {"sharply": 1.5, "significantly": 1.4, "strongly": 1.4, "massive": 1.5, "huge": 1.4,
                "slightly": 0.6, "marginally": 0.6, "modestly": 0.7}
TOKEN = re.compile(r"[a-z][a-z\-]+")


def lexicon_score(text: str) -> dict:
    t = (text or "").lower()
    score, hits = 0.0, []
    for ph, w in PHRASES.items():
        if ph in t:
            score += w
            hits.append(ph)
            t = t.replace(ph, " ")
    toks = TOKEN.findall(t)
    for i, tok in enumerate(toks):
        w = 1.0 if tok in POSITIVE else -1.0 if tok in NEGATIVE else 0.0
        if not w:
            continue
        window = toks[max(0, i - 3):i]
        if any(x in NEGATORS for x in window):
            w = -w * 0.8
        for x in window:
            w *= INTENSIFIERS.get(x, 1.0)
        score += w
        hits.append(tok)
    norm = score / (abs(score) + 2.0)
    label = "positive" if norm > 0.15 else "negative" if norm < -0.15 else "neutral"
    return {"score": round(norm, 3), "label": label, "terms": hits[:8], "engine": "lexicon"}


@lru_cache(maxsize=1)
def _finbert():
    if os.environ.get("ARVIA_FINBERT", "0") != "1":
        return None
    try:
        from transformers import pipeline

        return pipeline("text-classification", model="ProsusAI/finbert", top_k=None)
    except Exception as exc:  # pragma: no cover
        log.warning("FinBERT unavailable (%s); using lexicon engine", exc)
        return None


def score(text: str) -> dict:
    fb = _finbert()
    if fb is not None:
        try:
            res = {d["label"]: d["score"] for d in fb(text[:512])[0]}
            s = res.get("positive", 0) - res.get("negative", 0)
            label = max(res, key=res.get)
            return {"score": round(s, 3), "label": label, "terms": [], "engine": "finbert"}
        except Exception as exc:  # pragma: no cover
            log.warning("FinBERT inference failed: %s", exc)
    return lexicon_score(text)


def aggregate(items: list[dict]) -> dict:
    if not items:
        return {"score": 0.0, "label": "unavailable", "count": 0}
    ws = [0.85 ** i for i in range(len(items))]
    s = sum(w * it["sentiment"]["score"] for w, it in zip(ws, items)) / sum(ws)
    label = "positive" if s > 0.1 else "negative" if s < -0.1 else "neutral"
    pos = sum(1 for it in items if it["sentiment"]["label"] == "positive")
    neg = sum(1 for it in items if it["sentiment"]["label"] == "negative")
    return {"score": round(s, 3), "label": label, "count": len(items), "positive": pos, "negative": neg}
