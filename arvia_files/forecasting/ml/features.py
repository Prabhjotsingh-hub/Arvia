from __future__ import annotations

import numpy as np
import pandas as pd

HORIZONS = (5, 20, 60)
LOOKBACK = 20

TARGET_COLS = [f"Target_{k}_{h}d" for h in HORIZONS for k in ("Up", "Ret", "Vol", "Price")]

RANK_SOURCES = ["Ret_20", "Ret_60", "Ret_120", "Vol_20", "Dist_52w_high", "RSI",
                "Rel_Ret_20", "Dlv_pct", "Vol_Ratio", "Ret_5"]


def _safe_div(a, b):
    return a / b.replace(0, np.nan)


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, 1e-9)
    return 100 - 100 / (1 + rs)


def market_features(mkt: dict[str, pd.DataFrame]) -> pd.DataFrame:
    n = mkt["NIFTY50"]["Close"]
    r = np.log(n / n.shift(1))
    f = pd.DataFrame(index=n.index)
    f["Mkt_Ret_1"] = r
    f["Mkt_Ret_5"] = np.log(n / n.shift(5))
    f["Mkt_Ret_20"] = np.log(n / n.shift(20))
    f["Mkt_Ret_60"] = np.log(n / n.shift(60))
    f["Mkt_Vol_20"] = r.rolling(20).std()
    f["Mkt_MA_dist_50"] = n / n.rolling(50).mean() - 1
    f["Mkt_MA_dist_200"] = n / n.rolling(200).mean() - 1
    f["Mkt_Drawdown"] = n / n.rolling(252, min_periods=60).max() - 1
    rv = r.rolling(20).std()
    pct = rv.rolling(252, min_periods=126).rank(pct=True)
    f["Mkt_RV_pct"] = pct
    f["Regime"] = np.select([pct < 0.15, pct > 0.85], [0, 2], default=1).astype(float)
    f.loc[pct.isna(), "Regime"] = np.nan
    if "INDIAVIX" in mkt:
        v = mkt["INDIAVIX"]["Close"].reindex(n.index).ffill()
        f["VIX"] = v / 100.0
        f["VIX_chg_20"] = np.log(v / v.shift(20))
    else:
        f["VIX"] = np.nan
        f["VIX_chg_20"] = np.nan
    return f


def stock_features(df: pd.DataFrame, mkt_f: pd.DataFrame, mkt_close: pd.Series,
                   sector_close: pd.Series | None = None, with_targets: bool = True) -> pd.DataFrame:
    df = df.copy()
    c, h, l, o, v = df["Close"], df["High"], df["Low"], df["Open"], df["Volume"]
    f = pd.DataFrame(index=df.index)
    ret = c.pct_change()
    lr = np.log(c / c.shift(1))

    f["Ret_1"] = lr
    f["HL_Ratio"] = (h - l) / c
    f["OC_Ratio"] = (c - o) / o
    f["Overnight_Gap"] = o / c.shift(1) - 1
    for w in (5, 20, 60, 120, 252):
        f[f"Ret_{w}"] = np.log(c / c.shift(w))
    for w in (5, 10, 20, 50, 200):
        f[f"MA_dist_{w}"] = c / c.rolling(w).mean() - 1
    hi252 = h.rolling(252, min_periods=120).max()
    lo252 = l.rolling(252, min_periods=120).min()
    f["Dist_52w_high"] = c / hi252 - 1
    f["Dist_52w_low"] = c / lo252 - 1

    for w in (5, 10, 20, 60):
        f[f"Vol_{w}"] = lr.rolling(w).std()
    f["Vol_term"] = _safe_div(f["Vol_5"], f["Vol_60"])
    f["Parkinson_20"] = np.sqrt((np.log(h / l) ** 2).rolling(20).mean() / (4 * np.log(2)))
    f["Downside_Vol_20"] = lr.clip(upper=0).rolling(20).std()
    tr = pd.concat([h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
    f["ATR_pct"] = tr.ewm(alpha=1 / 14, adjust=False).mean() / c

    f["RSI"] = _rsi(c) / 100.0
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    macd = (ema12 - ema26) / ema26
    sig = macd.ewm(span=9, adjust=False).mean()
    f["MACD_pct"], f["MACD_Signal_pct"], f["MACD_Hist_pct"] = macd, sig, macd - sig
    ma20, sd20 = c.rolling(20).mean(), c.rolling(20).std()
    f["BB_Width"] = 4 * sd20 / ma20
    f["BB_Pos"] = (c - (ma20 - 2 * sd20)) / (4 * sd20 + 1e-9)

    vma20 = v.rolling(20).mean()
    f["Vol_Ratio"] = np.log((v + 1) / (vma20 + 1))
    tp = (h + l + c) / 3
    vwap = (tp * v).rolling(20).sum() / (v.rolling(20).sum() + 1e-9)
    f["VWAP_dist"] = c / vwap - 1
    obv = (np.sign(ret) * v).fillna(0).cumsum()
    f["OBV_slope"] = (obv - obv.shift(20)) / (v.rolling(20).sum() + 1e-9)
    turnover = c * v
    f["Amihud"] = np.log1p((ret.abs() / (turnover + 1)).rolling(20).mean() * 1e9)
    f["Turnover_log"] = np.log1p(turnover.rolling(20).mean())
    dlv = df.get("DlvQty")
    if dlv is not None and dlv.notna().any():
        dp = (dlv / v.replace(0, np.nan)).clip(0, 1)
        f["Dlv_pct"] = dp
        f["Dlv_pct_ratio"] = dp / dp.rolling(20, min_periods=10).mean() - 1
    else:
        f["Dlv_pct"] = np.nan
        f["Dlv_pct_ratio"] = np.nan

    mc = mkt_close.reindex(df.index).ffill()
    mr = np.log(mc / mc.shift(1))
    f["Rel_Ret_20"] = f["Ret_20"] - np.log(mc / mc.shift(20))
    f["Rel_Ret_60"] = f["Ret_60"] - np.log(mc / mc.shift(60))
    cov = lr.rolling(60).cov(mr)
    var = mr.rolling(60).var()
    f["Beta_60"] = cov / var
    f["Corr_60"] = lr.rolling(60).corr(mr)
    f["Idio_Vol_60"] = (lr - f["Beta_60"] * mr).rolling(60).std()
    if sector_close is not None:
        sc = sector_close.reindex(df.index).ffill()
        f["Sec_Rel_Ret_20"] = f["Ret_20"] - np.log(sc / sc.shift(20))
        f["Sec_Ret_20"] = np.log(sc / sc.shift(20))
    else:
        f["Sec_Rel_Ret_20"] = f["Rel_Ret_20"]
        f["Sec_Ret_20"] = np.log(mc / mc.shift(20))

    dow, mon = df.index.dayofweek, df.index.month
    f["Sin_Day"], f["Cos_Day"] = np.sin(2 * np.pi * dow / 5), np.cos(2 * np.pi * dow / 5)
    f["Sin_Month"], f["Cos_Month"] = np.sin(2 * np.pi * mon / 12), np.cos(2 * np.pi * mon / 12)

    f = f.join(mkt_f.reindex(f.index.union(mkt_f.index)).ffill(limit=10).reindex(f.index), how="left")
    f["Close"] = c

    if with_targets:
        for hz in HORIZONS:
            fwd = np.log(c.shift(-hz) / c)
            f[f"Target_Up_{hz}d"] = (fwd > 0).astype(float).where(fwd.notna())
            f[f"Target_Ret_{hz}d"] = fwd
            f[f"Target_Vol_{hz}d"] = lr.rolling(hz).std().shift(-hz)
            f[f"Target_Price_{hz}d"] = c.shift(-hz)

    f.replace([np.inf, -np.inf], np.nan, inplace=True)
    return f


def add_cross_sectional_ranks(panel: pd.DataFrame) -> pd.DataFrame:
    g = panel.groupby(level=0)
    for col in RANK_SOURCES:
        if col in panel:
            panel[f"CS_{col}"] = g[col].rank(pct=True)
    return panel


def build_panel(histories: dict[str, pd.DataFrame], mkt: dict[str, pd.DataFrame],
                sector_of, sector_index: dict[str, str], start: str | None = "2012-01-01",
                with_targets: bool = True, min_rows: int = 260) -> pd.DataFrame:
    mkt_f = market_features(mkt)
    mkt_close = mkt["NIFTY50"]["Close"]
    frames = []
    for sym, df in histories.items():
        if df is None or len(df) < min_rows:
            continue
        d = df[df.index >= pd.Timestamp(start) - pd.Timedelta(days=500)] if start else df
        sec_code = sector_index.get(sector_of(sym))
        sec_close = mkt[sec_code]["Close"] if sec_code and sec_code in mkt else None
        f = stock_features(d, mkt_f, mkt_close, sec_close, with_targets=with_targets)
        f["Ticker"] = sym
        frames.append(f)
    panel = pd.concat(frames)
    panel.index.name = "Date"
    if start:
        panel = panel[panel.index >= pd.Timestamp(start)]
    panel = panel.sort_index()
    panel = add_cross_sectional_ranks(panel)
    return panel


def feature_columns(panel: pd.DataFrame) -> list[str]:
    drop = set(TARGET_COLS) | {"Ticker", "Close"}
    return [c for c in panel.columns if c not in drop and not c.startswith("Target_")]


FEATURE_GLOSSARY = {
    "Ret_5": "1-week price momentum", "Ret_20": "1-month price momentum",
    "Ret_60": "3-month price momentum", "Ret_120": "6-month price momentum",
    "Ret_252": "12-month price momentum", "Ret_1": "yesterday's move",
    "MA_dist_5": "distance from 5-day average", "MA_dist_10": "distance from 10-day average",
    "MA_dist_20": "distance from 20-day average", "MA_dist_50": "distance from 50-day average",
    "MA_dist_200": "distance from 200-day average", "Dist_52w_high": "distance from 52-week high",
    "Dist_52w_low": "distance from 52-week low", "Vol_5": "1-week realised volatility",
    "Vol_10": "2-week realised volatility", "Vol_20": "1-month realised volatility",
    "Vol_60": "3-month realised volatility", "Vol_term": "short vs long volatility ratio",
    "Parkinson_20": "intraday range volatility", "Downside_Vol_20": "downside volatility",
    "ATR_pct": "average true range", "RSI": "RSI (14) momentum oscillator",
    "MACD_pct": "MACD trend strength", "MACD_Signal_pct": "MACD signal line",
    "MACD_Hist_pct": "MACD histogram", "BB_Width": "Bollinger band width",
    "BB_Pos": "position within Bollinger bands", "Vol_Ratio": "volume vs 20-day average",
    "VWAP_dist": "distance from 20-day VWAP", "OBV_slope": "on-balance-volume flow",
    "Amihud": "illiquidity (Amihud)", "Turnover_log": "traded value",
    "Dlv_pct": "delivery percentage", "Dlv_pct_ratio": "delivery % vs its 20-day average",
    "Rel_Ret_20": "1-month return relative to NIFTY 50", "Rel_Ret_60": "3-month return relative to NIFTY 50",
    "Beta_60": "beta to NIFTY 50", "Corr_60": "correlation with NIFTY 50",
    "Idio_Vol_60": "stock-specific volatility", "Sec_Rel_Ret_20": "1-month return relative to its sector",
    "Sec_Ret_20": "sector index 1-month return", "Mkt_Ret_1": "NIFTY 50 daily move",
    "Mkt_Ret_5": "NIFTY 50 1-week return", "Mkt_Ret_20": "NIFTY 50 1-month return",
    "Mkt_Ret_60": "NIFTY 50 3-month return", "Mkt_Vol_20": "NIFTY 50 volatility",
    "Mkt_MA_dist_50": "NIFTY 50 vs its 50-day average", "Mkt_MA_dist_200": "NIFTY 50 vs its 200-day average",
    "Mkt_Drawdown": "NIFTY 50 drawdown from 1-year high", "Mkt_RV_pct": "market volatility percentile",
    "Regime": "market volatility regime", "VIX": "India VIX level", "VIX_chg_20": "India VIX 1-month change",
    "HL_Ratio": "daily high-low range", "OC_Ratio": "open-to-close move", "Overnight_Gap": "overnight gap",
    "Sin_Day": "day-of-week effect", "Cos_Day": "day-of-week effect",
    "Sin_Month": "month-of-year seasonality", "Cos_Month": "month-of-year seasonality",
}


def describe_feature(col: str) -> str:
    if col.startswith("CS_"):
        base = col[3:]
        return f"cross-sectional rank of {FEATURE_GLOSSARY.get(base, base)}"
    return FEATURE_GLOSSARY.get(col, col.replace("_", " "))


_LEVEL_PCT = {"Vol_5", "Vol_10", "Vol_20", "Vol_60", "ATR_pct", "Parkinson_20", "Downside_Vol_20", "Idio_Vol_60",
              "Mkt_Vol_20", "BB_Width", "HL_Ratio", "Dlv_pct"}
_SIGNED_PCT_PREFIX = ("Ret_", "MA_dist_", "Dist_52w", "Rel_Ret", "Sec_Rel", "Sec_Ret", "Mkt_Ret", "Mkt_MA_dist",
                      "Mkt_Drawdown", "VWAP_dist", "OC_Ratio", "Overnight_Gap", "Dlv_pct_ratio", "VIX_chg", "MACD")
CALENDAR = {"Sin_Day", "Cos_Day", "Sin_Month", "Cos_Month"}


def format_feature_value(col: str, v) -> str:
    if v is None:
        return "n/a"
    if col.startswith("CS_") or col in ("Mkt_RV_pct", "BB_Pos"):
        return f"{100 * v:.0f}th percentile"
    if col == "RSI":
        return f"RSI {100 * v:.0f}"
    if col == "VIX":
        return f"{100 * v:.1f}"
    if col == "Regime":
        return {0: "calm", 1: "normal", 2: "stressed"}.get(int(round(v)), str(v))
    if col == "Vol_Ratio":
        return f"{np.exp(v):.2f}× average"
    if col == "Vol_term":
        return f"{v:.2f}×"
    if col in _LEVEL_PCT:
        return f"{100 * v:.1f}%"
    if col.startswith(_SIGNED_PCT_PREFIX):
        return f"{100 * v:+.1f}%"
    return f"{v:.2f}"
