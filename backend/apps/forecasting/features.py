import numpy as np
import pandas as pd


def wilder(series, period):
    return series.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def rsi(close, period=14):
    delta = close.diff()
    gain = wilder(delta.clip(lower=0), period)
    loss = wilder((-delta).clip(lower=0), period)
    rs = gain / loss.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50.0)


def atr_norm(frame, period=14):
    prev = frame["close"].shift(1)
    true_range = pd.concat(
        [frame["high"] - frame["low"], (frame["high"] - prev).abs(), (frame["low"] - prev).abs()], axis=1
    ).max(axis=1)
    return wilder(true_range, period) / frame["close"]


FIB_LEVELS = (0.236, 0.382, 0.5, 0.618)

FEATURE_COLUMNS = [
    "ret_1", "ret_5", "ret_10", "ret_20", "ret_60", "rsi_14", "ppo", "ppo_hist", "bb_width", "bb_pos",
    "atr_norm", "obv_norm", "vwap_ratio", "vol_roc", "amihud", "rv_20", "rv_60", "fib_pos",
    "fib_236", "fib_382", "fib_500", "fib_618", "dow_sin", "dow_cos", "month_sin", "month_cos",
]


def build_features(frame):
    close = frame["close"]
    volume = frame["volume"].astype(float)
    log_close = np.log(close)
    ret1 = log_close.diff()
    out = pd.DataFrame(index=frame.index)
    out["ret_1"] = ret1
    for window in (5, 10, 20, 60):
        out[f"ret_{window}"] = log_close.diff(window)
    out["rsi_14"] = rsi(close) / 100.0
    fast = close.ewm(span=12, adjust=False).mean()
    slow = close.ewm(span=26, adjust=False).mean()
    out["ppo"] = (fast - slow) / slow
    out["ppo_hist"] = out["ppo"] - out["ppo"].ewm(span=9, adjust=False).mean()
    ma20 = close.rolling(20).mean()
    sd20 = close.rolling(20).std()
    out["bb_width"] = (4 * sd20) / ma20
    out["bb_pos"] = (close - (ma20 - 2 * sd20)) / (4 * sd20).replace(0, np.nan)
    out["atr_norm"] = atr_norm(frame)
    obv = (np.sign(ret1.fillna(0)) * volume).cumsum()
    out["obv_norm"] = (obv - obv.rolling(60).mean()) / obv.rolling(60).std().replace(0, np.nan)
    typical = (frame["high"] + frame["low"] + close) / 3
    vwap20 = (typical * volume).rolling(20).sum() / volume.rolling(20).sum().replace(0, np.nan)
    out["vwap_ratio"] = close / vwap20 - 1
    out["vol_roc"] = volume.pct_change(5).replace([np.inf, -np.inf], np.nan).clip(-5, 5)
    out["amihud"] = (ret1.abs() / (close * volume).replace(0, np.nan)).rolling(20).mean() * 1e6
    out["rv_20"] = ret1.rolling(20).std() * np.sqrt(252)
    out["rv_60"] = ret1.rolling(60).std() * np.sqrt(252)
    high = close.rolling(252, min_periods=60).max()
    low = close.rolling(252, min_periods=60).min()
    span = (high - low).replace(0, np.nan)
    out["fib_pos"] = (close - low) / span
    for level in FIB_LEVELS:
        out[f"fib_{int(round(level * 1000))}"] = (close - (high - level * span)) / close
    weekday = frame.index.dayofweek
    month = frame.index.month
    out["dow_sin"] = np.sin(2 * np.pi * weekday / 5)
    out["dow_cos"] = np.cos(2 * np.pi * weekday / 5)
    out["month_sin"] = np.sin(2 * np.pi * month / 12)
    out["month_cos"] = np.cos(2 * np.pi * month / 12)
    return out.replace([np.inf, -np.inf], np.nan)[FEATURE_COLUMNS]


def current_regime(features):
    realized = features["rv_20"].dropna()
    if len(realized) < 60:
        return "normal", 0.5
    window = realized.iloc[-252:]
    percentile = float((window <= window.iloc[-1]).mean())
    if percentile <= 0.33:
        return "low_vol_bull", percentile
    if percentile >= 0.67:
        return "high_vol_bear", percentile
    return "normal", percentile
