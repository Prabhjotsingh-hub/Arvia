from __future__ import annotations

import logging
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib.parse import quote_plus

import requests
from django.conf import settings
from django.core.cache import cache

from . import sentiment
from .universe import company_name, normalise_symbol

log = logging.getLogger("arvia.market")
RSS = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"


def _query_for(symbol: str) -> str:
    name = company_name(symbol).replace(" Ltd", "").replace("(", "").replace(")", "")
    short = name.split(" ex-")[0]
    return f'"{short}" OR "{symbol}" share price when:14d'


def fetch_headlines(symbol: str, limit: int = 12) -> dict:
    sym = normalise_symbol(symbol)
    key = f"news:{sym}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    if not getattr(settings, "ARVIA_NEWS_ENABLED", True):
        return {"status": "disabled", "items": [], "aggregate": sentiment.aggregate([])}
    try:
        r = requests.get(RSS.format(q=quote_plus(_query_for(sym))), timeout=8,
                         headers={"User-Agent": "Mozilla/5.0 ARVIA-research"})
        r.raise_for_status()
        root = ET.fromstring(r.content)
        items = []
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            if not title:
                continue
            src = it.find("source")
            pub = it.findtext("pubDate")
            try:
                ts = parsedate_to_datetime(pub).isoformat() if pub else None
            except Exception:
                ts = None
            clean = title.rsplit(" - ", 1)[0] if src is not None else title
            items.append({
                "title": clean, "url": it.findtext("link"), "source": src.text if src is not None else "",
                "published": ts, "sentiment": sentiment.score(clean),
            })
            if len(items) >= limit:
                break
        items.sort(key=lambda x: x["published"] or "", reverse=True)
        out = {"status": "ok", "items": items, "aggregate": sentiment.aggregate(items),
               "fetched_at": time.time()}
        cache.set(key, out, 1800)
        return out
    except Exception as exc:
        log.info("news unavailable for %s: %s", sym, exc)
        out = {"status": "unavailable", "items": [], "aggregate": sentiment.aggregate([]),
               "error": "News feed not reachable from this server."}
        cache.set(key, out, 300)
        return out
