from __future__ import annotations

import io
import logging
import os
import threading
import time
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests

from .universe import INDEX_NAMES, INDICES, normalise_symbol

log = logging.getLogger("arvia.market")

EOD2_BASE = os.environ.get(
    "ARVIA_EOD2_BASE",
    "https://raw.githubusercontent.com/BennyThadikaran/eod2_data/main/daily/",
)
try:
    from django.conf import settings

    RAW_DIR = Path(settings.ARVIA_DATA_DIR) / "raw"
    CACHE_TTL = int(getattr(settings, "ARVIA_DATA_TTL_SECONDS", 6 * 3600))
except Exception:
    RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
    CACHE_TTL = 6 * 3600
RAW_DIR.mkdir(parents=True, exist_ok=True)

_locks: dict[str, threading.Lock] = {}
_mem: dict[str, tuple[float, pd.DataFrame]] = {}
_session = requests.Session()
_session.headers.update({"User-Agent": "ARVIA-research/1.0"})


class DataUnavailable(Exception):
    pass


def _file_key(symbol: str) -> str:
    if symbol in INDEX_NAMES:
        return INDEX_NAMES[symbol]
    return symbol.lower()


def _cache_path(symbol: str) -> Path:
    return RAW_DIR / f"{symbol.replace('&', '_and_')}.csv"


def _download_eod2(symbol: str) -> pd.DataFrame:
    url = EOD2_BASE + quote(_file_key(symbol) + ".csv")
    r = _session.get(url, timeout=30)
    if r.status_code != 200:
        raise DataUnavailable(f"{symbol}: HTTP {r.status_code} from data source")
    df = pd.read_csv(io.StringIO(r.text))
    return _clean(df)


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns={"DLV_QTY": "DlvQty"})
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.set_index("Date").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    keep = ["Open", "High", "Low", "Close", "Volume"]
    out = df[keep].astype(float)
    out["DlvQty"] = pd.to_numeric(df.get("DlvQty", np.nan), errors="coerce")
    out = out[(out["Close"] > 0) & out["Close"].notna()]
    return out


def adjust_corporate_actions(df: pd.DataFrame, thresh: float = 0.25) -> pd.DataFrame:
    if len(df) < 2:
        return df
    df = df.astype(float)
    prev_close = df["Close"].shift(1)
    gap = np.log(df["Open"] / prev_close)
    cc = np.log(df["Close"] / prev_close)
    events = df.index[(gap.abs() > thresh) & (cc.abs() > thresh) & (np.sign(gap) == np.sign(cc))]
    for d in events:
        ratio = float(df.at[d, "Open"] / prev_close.loc[d])
        before = df.index < d
        df.loc[before, ["Open", "High", "Low", "Close"]] *= ratio
        df.loc[before, ["Volume", "DlvQty"]] /= ratio
    return df


def get_history(symbol: str, refresh: bool = False, allow_stale: bool = True) -> pd.DataFrame:
    sym = symbol if symbol in INDEX_NAMES else normalise_symbol(symbol)
    now = time.time()
    if not refresh and sym in _mem and now - _mem[sym][0] < CACHE_TTL:
        return _mem[sym][1]

    lock = _locks.setdefault(sym, threading.Lock())
    with lock:
        path = _cache_path(sym)
        fresh = path.exists() and (now - path.stat().st_mtime) < CACHE_TTL
        df = None
        if path.exists() and (fresh and not refresh):
            df = pd.read_csv(path, index_col=0, parse_dates=True)
        else:
            try:
                df = _download_eod2(sym)
                df.to_csv(path)
            except Exception as exc:
                if path.exists() and allow_stale:
                    log.warning("Using stale cache for %s (%s)", sym, exc)
                    df = pd.read_csv(path, index_col=0, parse_dates=True)
                    os.utime(path, None)
                else:
                    raise DataUnavailable(str(exc)) from exc
        df = _maybe_append_live_bar(sym, df)
        if sym not in INDEX_NAMES:
            df = adjust_corporate_actions(df)
        _mem[sym] = (now, df)
        return df


_YF_STATE = {"ok": None, "checked": 0.0}


def _maybe_append_live_bar(sym: str, df: pd.DataFrame) -> pd.DataFrame:
    try:
        from django.conf import settings

        if not getattr(settings, "ARVIA_USE_YFINANCE", True):
            return df
    except Exception:
        pass
    if sym in INDEX_NAMES:
        return df
    if _YF_STATE["ok"] is False and time.time() - _YF_STATE["checked"] < 1800:
        return df
    try:
        import yfinance as yf

        hist = yf.Ticker(f"{sym}.NS").history(period="5d", interval="1d", auto_adjust=False)
        _YF_STATE.update(ok=True, checked=time.time())
        if hist is None or hist.empty:
            return df
        hist.index = pd.to_datetime(hist.index).tz_localize(None).normalize()
        newer = hist[hist.index > df.index.max()]
        if newer.empty:
            return df
        add = newer[["Open", "High", "Low", "Close", "Volume"]].astype(float)
        add["DlvQty"] = np.nan
        return pd.concat([df, add]).sort_index()
    except Exception:
        _YF_STATE.update(ok=False, checked=time.time())
        return df


def get_fundamentals(symbol: str) -> dict:
    if _YF_STATE["ok"] is False and time.time() - _YF_STATE["checked"] < 1800:
        return {}
    try:
        import yfinance as yf

        info = yf.Ticker(f"{normalise_symbol(symbol)}.NS").fast_info
        return {"marketCap": getattr(info, "market_cap", None)}
    except Exception:
        return {}


def get_many(symbols, refresh=False, workers: int = 8) -> dict[str, pd.DataFrame]:
    from concurrent.futures import ThreadPoolExecutor

    def one(s):
        try:
            return s, get_history(s, refresh=refresh)
        except DataUnavailable as exc:
            log.warning("skip %s: %s", s, exc)
            return s, None

    with ThreadPoolExecutor(max_workers=workers) as ex:
        return {s: df for s, df in ex.map(one, symbols) if df is not None}


def index_codes():
    return list(INDICES.values())
