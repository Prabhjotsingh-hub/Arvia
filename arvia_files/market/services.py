from __future__ import annotations

import numpy as np
import pandas as pd

from . import providers
from .universe import INDEX_NAMES, company_name, normalise_symbol, sector_of

RANGES = {"1M": 22, "3M": 66, "6M": 130, "1Y": 252, "3Y": 756, "5Y": 1260, "MAX": None}


def _fmt_volume(v):
    if v is None or np.isnan(v):
        return "—"
    for div, suf in ((1e7, "Cr"), (1e5, "L"), (1e3, "K")):
        if v >= div:
            return f"{v / div:.1f}{suf}"
    return f"{int(v)}"


def quote(symbol: str) -> dict:
    sym = symbol if symbol in INDEX_NAMES else normalise_symbol(symbol)
    df = providers.get_history(sym)
    last, prev = df.iloc[-1], df.iloc[-2]
    yr = df.iloc[-252:]
    chg = float(last.Close - prev.Close)
    dlv = last.get("DlvQty")
    out = {
        "symbol": sym,
        "name": company_name(sym) if sym not in INDEX_NAMES else INDEX_NAMES[sym].upper(),
        "sector": sector_of(sym) if sym not in INDEX_NAMES else "Index",
        "exchange": "NSE",
        "currency": "INR",
        "asOf": df.index[-1].strftime("%Y-%m-%d"),
        "price": round(float(last.Close), 2),
        "open": round(float(last.Open), 2),
        "high": round(float(last.High), 2),
        "low": round(float(last.Low), 2),
        "prevClose": round(float(prev.Close), 2),
        "change": round(chg, 2),
        "changePct": round(100 * chg / float(prev.Close), 2),
        "direction": "up" if chg >= 0 else "down",
        "high52w": round(float(yr.High.max()), 2),
        "low52w": round(float(yr.Low.min()), 2),
        "volume": float(last.Volume),
        "volumeFmt": _fmt_volume(float(last.Volume)),
        "avgVolume20": float(df.Volume.iloc[-20:].mean()),
        "deliveryPct": round(100 * float(dlv) / float(last.Volume), 1)
        if dlv is not None and not pd.isna(dlv) and last.Volume else None,
        "ret1m": round(100 * (float(last.Close) / float(df.Close.iloc[-22]) - 1), 2) if len(df) > 22 else None,
        "ret1y": round(100 * (float(last.Close) / float(df.Close.iloc[-252]) - 1), 2) if len(df) > 252 else None,
        "vol20Annual": round(100 * float(np.log(df.Close).diff().iloc[-20:].std() * np.sqrt(252)), 1),
    }
    out["range52w"] = f"₹{out['low52w']:,.2f} – ₹{out['high52w']:,.2f}"
    return out


def chart(symbol: str, rng: str = "6M") -> dict:
    sym = symbol if symbol in INDEX_NAMES else normalise_symbol(symbol)
    df = providers.get_history(sym)
    n = RANGES.get(rng.upper(), 130)
    d = df if n is None else df.iloc[-n:]
    if len(d) > 600:
        d = d.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last",
                                     "Volume": "sum"}).dropna()
    c = d.Close
    return {
        "symbol": sym,
        "labels": [x.strftime("%Y-%m-%d") for x in d.index],
        "close": [round(float(x), 2) for x in c],
        "ma20": [None if pd.isna(x) else round(float(x), 2) for x in df.Close.rolling(20).mean().reindex(d.index)],
        "ma50": [None if pd.isna(x) else round(float(x), 2) for x in df.Close.rolling(50).mean().reindex(d.index)],
        "volume": [float(x) for x in d.Volume],
    }


def market_snapshot() -> list[dict]:
    out = []
    for code in ("NIFTY50", "NIFTYBANK", "NIFTYIT", "NIFTYENERGY", "NIFTYFMCG", "NIFTYPHARMA",
                 "NIFTYAUTO", "INDIAVIX"):
        try:
            df = providers.get_history(code)
            l, p = df.Close.iloc[-1], df.Close.iloc[-2]
            out.append({"symbol": code, "name": INDEX_NAMES[code].upper(), "value": round(float(l), 2),
                        "changePct": round(100 * (l / p - 1), 2), "direction": "up" if l >= p else "down",
                        "asOf": df.index[-1].strftime("%Y-%m-%d")})
        except providers.DataUnavailable:
            continue
    return out


def close_brief(symbols: list[str]) -> dict:
    snap = {s["symbol"]: s for s in market_snapshot()}
    lines = []
    n = snap.get("NIFTY50")
    if n:
        verb = "gained" if n["changePct"] >= 0 else "slipped"
        lines.append(f"The NIFTY 50 {verb} {abs(n['changePct']):.2f}% to {n['value']:,.2f} in the session of {n['asOf']}.")
    sectors = sorted([s for k, s in snap.items() if k not in ("NIFTY50", "INDIAVIX")], key=lambda s: s["changePct"])
    if sectors:
        top, bot = sectors[-1], sectors[0]
        lines.append(f"{top['name'].title()} led with {top['changePct']:+.2f}%, while {bot['name'].title()} "
                     f"lagged at {bot['changePct']:+.2f}%.")
    v = snap.get("INDIAVIX")
    if v:
        lines.append(f"India VIX was at {v['value']:.2f} ({v['changePct']:+.2f}%).")
    briefs = []
    for s in symbols:
        try:
            q = quote(s)
        except providers.DataUnavailable:
            continue
        rel = q["volume"] / q["avgVolume20"] if q["avgVolume20"] else 1
        vol_txt = ("on heavier-than-usual volume" if rel > 1.3 else
                   "on lighter-than-usual volume" if rel < 0.7 else "on volume near its 20-day average")
        if abs(q["changePct"]) < 0.005:
            txt = f"{q['name']} closed unchanged at ₹{q['price']:,.2f} {vol_txt}"
        else:
            verb = "rose" if q["change"] >= 0 else "fell"
            txt = f"{q['name']} {verb} {abs(q['changePct']):.2f}% to ₹{q['price']:,.2f} {vol_txt}"
        if q.get("deliveryPct"):
            txt += f"; delivery was {q['deliveryPct']:.0f}% of traded quantity"
        txt += "."
        briefs.append({"symbol": q["symbol"], "text": txt, "changePct": q["changePct"]})
    return {"asOf": n["asOf"] if n else None, "headline": " ".join(lines), "stocks": briefs, "ticker": list(snap.values())}


def drawdown_episodes(symbol: str = "NIFTY50", threshold: float = 0.10) -> list[dict]:
    c = providers.get_history(symbol)["Close"]
    peak, peak_d, trough, trough_d, out = c.iloc[0], c.index[0], c.iloc[0], c.index[0], []
    in_dd = False
    for d, v in c.items():
        if v >= peak:
            if in_dd and (peak - trough) / peak >= threshold:
                out.append({"peak": peak_d.strftime("%Y-%m-%d"), "trough": trough_d.strftime("%Y-%m-%d"),
                            "recovered": d.strftime("%Y-%m-%d"), "drop": round(100 * (trough / peak - 1), 1),
                            "days_to_recover": int(c.index.get_loc(d) - c.index.get_loc(trough_d)),
                            "trough_level": round(float(trough), 0)})
            peak, peak_d, trough, trough_d, in_dd = v, d, v, d, False
        elif v < trough or not in_dd:
            if v < peak:
                in_dd = True
            if v < trough or trough >= peak:
                trough, trough_d = v, d
    if in_dd and (peak - trough) / peak >= threshold:
        out.append({"peak": peak_d.strftime("%Y-%m-%d"), "trough": trough_d.strftime("%Y-%m-%d"), "recovered": None,
                    "drop": round(100 * (trough / peak - 1), 1), "days_to_recover": None,
                    "trough_level": round(float(trough), 0)})
    return out
