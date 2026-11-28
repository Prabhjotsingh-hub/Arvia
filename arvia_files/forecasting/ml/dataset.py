from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np
import pandas as pd

from .features import HORIZONS, LOOKBACK, build_panel, feature_columns

log = logging.getLogger("arvia.forecasting")

SPLITS = {
    "train_start": "2013-06-01",
    "val_start": "2022-01-01",
    "cal_start": "2023-01-01",
    "test_start": "2024-01-01",
}


def ret_scale(h: int) -> float:
    return 0.02 * np.sqrt(h)


def load_universe_data(refresh: bool = False):
    from market import providers
    from market.universe import INDICES, TRAINING_UNIVERSE

    hist = providers.get_many(TRAINING_UNIVERSE, refresh=refresh)
    mkt = providers.get_many(list(INDICES.values()), refresh=refresh)
    return hist, mkt


def make_panel(refresh: bool = False, start: str = "2012-06-01", with_targets=True) -> pd.DataFrame:
    from market.universe import SECTOR_INDEX, sector_of

    t = time.time()
    hist, mkt = load_universe_data(refresh)
    panel = build_panel(hist, mkt, sector_of, SECTOR_INDEX, start=start, with_targets=with_targets)
    log.info("panel %s built in %.1fs", panel.shape, time.time() - t)
    return panel


def targets_for(df: pd.DataFrame, h: int) -> dict[str, np.ndarray]:
    s = ret_scale(h)
    ret = df[f"Target_Ret_{h}d"].to_numpy(dtype=float)
    vol = df[f"Target_Vol_{h}d"].to_numpy(dtype=float)
    base_vol = df["Vol_60"].to_numpy(dtype=float)
    return {
        "trend": df[f"Target_Up_{h}d"].to_numpy(dtype=float),
        "price": np.clip(ret / s, -5, 5),
        "vol": np.clip(np.log(vol + 1e-4) - np.log(base_vol + 1e-4), -3, 3),
        "price_pred": np.clip(ret / s, -5, 5),
    }


def purged_masks(index: pd.DatetimeIndex, h: int):
    dates = np.sort(pd.DatetimeIndex(index).unique().values.astype("datetime64[ns]"))
    idx_pos = np.searchsorted(dates, pd.DatetimeIndex(index).values.astype("datetime64[ns]"))

    def first_pos(day):
        return int(np.searchsorted(dates, np.datetime64(pd.Timestamp(day), "ns")))

    p_tr0, p_va0, p_ca0, p_te0 = (first_pos(SPLITS[k]) for k in ("train_start", "val_start", "cal_start", "test_start"))
    train = (idx_pos >= p_tr0) & (idx_pos < p_va0 - h)
    es = (idx_pos >= p_va0) & (idx_pos < p_ca0 - h)
    cal = (idx_pos >= p_ca0) & (idx_pos < p_te0 - h)
    test = idx_pos >= p_te0
    return train, es, cal, test


@dataclass
class Scaler:
    cols: list
    mean: list
    std: list

    @classmethod
    def fit(cls, df: pd.DataFrame, cols):
        x = df[cols].astype(float)
        mu = x.mean()
        sd = x.std().replace(0, 1).fillna(1)
        return cls(list(cols), mu.fillna(0).tolist(), sd.tolist())

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        x = df[self.cols].to_numpy(dtype=np.float32)
        x = (x - np.asarray(self.mean, dtype=np.float32)) / np.asarray(self.std, dtype=np.float32)
        x = np.clip(x, -5, 5)
        return np.nan_to_num(x, nan=0.0).astype(np.float32)

    def to_json(self):
        return asdict(self)


class SequenceStore:

    def __init__(self, panel: pd.DataFrame, scaler: Scaler, lookback: int = LOOKBACK):
        self.lookback = lookback
        panel = panel.reset_index().sort_values(["Ticker", "Date"]).set_index("Date")
        self.frame = panel
        self.X = scaler.transform(panel)
        tick = panel["Ticker"].to_numpy()
        starts = np.r_[0, np.flatnonzero(tick[1:] != tick[:-1]) + 1]
        within = np.zeros(len(panel), dtype=np.int64)
        for s, e in zip(starts, np.r_[starts[1:], len(panel)]):
            within[s:e] = np.arange(e - s)
        self.valid_end = within >= lookback - 1
        self.offsets = np.arange(-lookback + 1, 1)

    def batch(self, ends: np.ndarray) -> np.ndarray:
        return self.X[ends[:, None] + self.offsets[None, :]]


def _clean_nan(o):
    if isinstance(o, float) and (np.isnan(o) or np.isinf(o)):
        return None
    if isinstance(o, dict):
        return {k: _clean_nan(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean_nan(v) for v in o]
    return o


def save_json(path: Path, obj):
    path.write_text(json.dumps(_clean_nan(json.loads(json.dumps(obj, default=float))), indent=2))


def load_json(path: Path):
    return json.loads(path.read_text())


__all__ = ["HORIZONS", "LOOKBACK", "SPLITS", "make_panel", "targets_for", "purged_masks",
           "Scaler", "SequenceStore", "ret_scale", "feature_columns", "save_json", "load_json"]
