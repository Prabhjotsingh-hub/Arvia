from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from .dataset import Scaler, load_json, ret_scale
from .features import CALENDAR, LOOKBACK, build_panel, describe_feature, format_feature_value
from .training import ALL_MODELS, DL_MODELS, GBDT_MODELS, apply_calibrator

log = logging.getLogger("arvia.forecasting")


class ArtifactsMissing(Exception):
    pass


class Forecaster:
    def __init__(self, artifact_dir: Path, panel_ttl: int = 1800):
        self.dir = Path(artifact_dir)
        self.panel_ttl = panel_ttl
        self._lock = threading.RLock()
        self._panel = None
        self._panel_t = 0.0
        self.meta = None
        self.metrics = {}
        self.trees = {}
        self.nets = {}
        self.reload()

    def reload(self):
        with self._lock:
            self.trees, self.nets = {}, {}
            meta_p = self.dir / "meta.json"
            if not meta_p.exists():
                self.meta = None
                log.warning("No trained artifacts in %s — run `python manage.py train_models`", self.dir)
                return
            self.meta = load_json(meta_p)
            mp = self.dir / "metrics.json"
            self.metrics = load_json(mp) if mp.exists() else {}
            hp = self.dir / "holdout_predictions.parquet"
            self.holdout = pd.read_parquet(hp) if hp.exists() else None
            self.scaler = Scaler(**self.meta["scaler"])
            self.fc = self.meta["feature_cols"]
            for name in GBDT_MODELS:
                p = self.dir / f"{name}.pkl"
                if p.exists():
                    self.trees[name] = joblib.load(p)
            if any((self.dir / f"{n}.pth").exists() for n in DL_MODELS):
                import torch

                from .architectures import DL_MODEL_MAP

                torch.set_num_threads(2)
                for name in DL_MODELS:
                    p = self.dir / f"{name}.pth"
                    if not p.exists():
                        continue
                    ck = torch.load(p, map_location="cpu", weights_only=False)
                    net = DL_MODEL_MAP[name](input_dim=ck["input_dim"], hidden_dim=ck["hidden_dim"])
                    net.load_state_dict(ck["state_dict"])
                    net.eval()
                    self.nets[name] = net
            log.info("Forecaster loaded: %d tree + %d DL models", len(self.trees), len(self.nets))

    @property
    def ready(self):
        return self.meta is not None and (self.trees or self.nets)

    def loaded_models(self):
        return [m for m in ALL_MODELS if m in self.trees or m in self.nets]

    def panel(self, refresh=False) -> pd.DataFrame:
        with self._lock:
            if not refresh and self._panel is not None and time.time() - self._panel_t < self.panel_ttl:
                return self._panel
            from market import providers
            from market.universe import INDICES, SECTOR_INDEX, TRAINING_UNIVERSE, sector_of

            hist = providers.get_many(TRAINING_UNIVERSE)
            mkt = providers.get_many(list(INDICES.values()))
            last = max(df.index.max() for df in hist.values())
            start = (last - pd.Timedelta(days=420)).strftime("%Y-%m-%d")
            p = build_panel(hist, mkt, sector_of, SECTOR_INDEX, start=start, with_targets=False)
            p = p.reset_index().sort_values(["Ticker", "Date"]).set_index("Date")
            self._panel, self._panel_t = p, time.time()
            return p

    def as_of(self):
        return self.panel().index.max()

    def _rows(self, symbols):
        p = self.panel()
        out = {}
        for s in symbols:
            g = p[p["Ticker"] == s]
            if len(g) >= LOOKBACK:
                out[s] = g
        return out

    def predict_many(self, symbols, horizons=(5, 20, 60), models=None):
        if not self.ready:
            raise ArtifactsMissing("Models are not trained yet. Run: python manage.py train_models")
        models = [m for m in (models or self.loaded_models()) if m in self.trees or m in self.nets]
        rows = self._rows(symbols)
        if not rows:
            return {}
        syms = list(rows)
        last = pd.concat([rows[s].iloc[[-1]] for s in syms])
        Xlast = last[self.fc]
        close = last["Close"].to_numpy()
        vol60 = last["Vol_60"].to_numpy() + 1e-4
        raw = {}
        for name in models:
            if name in self.trees:
                raw[name] = {}
                for h in horizons:
                    mm = self.trees[name][h]
                    raw[name][h] = {
                        "trend": mm["trend"].predict_proba(Xlast)[:, 1],
                        "price": mm["price"].predict(Xlast),
                        "vol": mm["vol"].predict(Xlast),
                        "price_pred": mm["price_pred"].predict(Xlast),
                    }
            elif name in self.nets:
                import torch

                seq = np.stack([self.scaler.transform(rows[s].iloc[-LOOKBACK:]) for s in syms])
                with torch.no_grad():
                    o = self.nets[name](torch.from_numpy(seq))
                hz = self.meta["horizons"]
                raw[name] = {
                    h: {
                        "trend": torch.sigmoid(o["trend"][:, hz.index(h)]).numpy(),
                        "price": o["price"][:, hz.index(h)].numpy(),
                        "vol": o["vol"][:, hz.index(h)].numpy(),
                        "price_pred": o["price_pred"][:, hz.index(h)].numpy(),
                    }
                    for h in horizons
                }
        result = {s: {h: {} for h in horizons} for s in syms}
        for h in horizons:
            hk = str(h)
            s_ = ret_scale(h)
            w = self.meta["ensemble_weights"].get(hk, {})
            w = {k: v for k, v in w.items() if k in raw}
            tot = sum(w.values()) or 1.0
            ens = {"trend": 0.0, "price": 0.0, "vol": 0.0, "price_pred": 0.0}
            for name in raw:
                v = dict(raw[name][h])
                rc = self.meta.get("recalibration", {}).get(name, {}).get(hk)
                if rc:
                    v["price"] = v["price"] * rc["price_k"]
                    v["price_pred"] = v["price_pred"] * rc["price_pred_k"]
                    v["vol"] = rc["vol_a"] + rc["vol_b"] * v["vol"]
                p_up = apply_calibrator(self.meta["calibrators"].get(name, {}).get(hk), v["trend"])
                thr = self.meta["thresholds"].get(name, {}).get(hk, 0.05)
                wi = w.get(name, 0.0) / tot
                ens["trend"] = ens["trend"] + wi * p_up
                for k in ("price", "vol", "price_pred"):
                    ens[k] = ens[k] + wi * v[k]
                for i, s in enumerate(syms):
                    result[s][h][name] = self._format(p_up[i], v["price"][i], v["vol"][i], v["price_pred"][i],
                                                      close[i], vol60[i], h, s_, thr)
            if w:
                p_ens = apply_calibrator(self.meta["calibrators"].get("Ensemble", {}).get(hk), ens["trend"])
                thr = self.meta["thresholds"].get("Ensemble", {}).get(hk, 0.05)
                for i, s in enumerate(syms):
                    d = self._format(p_ens[i], ens["price"][i], ens["vol"][i], ens["price_pred"][i],
                                     close[i], vol60[i], h, s_, thr)
                    ups = sum(1 for n in raw if result[s][h][n]["trend"] == "up")
                    d["agreement"] = round(100 * max(ups, len(raw) - ups) / len(raw), 1)
                    d["modelsUp"], d["modelsTotal"] = ups, len(raw)
                    result[s][h]["Ensemble"] = d
        asof = self.as_of().strftime("%Y-%m-%d")
        for s in syms:
            result[s]["_meta"] = {"asOf": asof, "close": float(rows[s]["Close"].iloc[-1])}
        return result

    @staticmethod
    def _format(p_up, price, vol, price_pred, close, vol60, h, s_, thr):
        p_up = float(np.clip(p_up, 0.0, 1.0))
        exp_ret = float(np.expm1(price * s_))
        daily_vol = float(np.exp(vol) * vol60)
        return {
            "trend": "up" if p_up >= 0.5 else "down",
            "probUp": round(p_up, 4),
            "confidence": round(100 * max(p_up, 1 - p_up), 1),
            "highConviction": bool(abs(p_up - 0.5) >= thr),
            "priceReturn": round(100 * exp_ret, 2),
            "volatility": round(float(100 * daily_vol * np.sqrt(h)), 2),
            "volatilityAnnual": round(float(100 * daily_vol * np.sqrt(252)), 1),
            "pricePred": round(float(close * np.exp(price_pred * s_)), 2),
            "source": "model",
        }

    def track_record(self, symbol, horizon):
        if self.holdout is None:
            return None
        d = self.holdout[(self.holdout.ticker == symbol) & (self.holdout.horizon == horizon)]
        if len(d) < 30:
            return None
        hit = (d.p_up >= 0.5) == (d.up == 1)
        hc = d.high_conf.astype(bool)
        return {"n": int(len(d)), "accuracy": round(float(hit.mean()), 4),
                "high_conf_n": int(hc.sum()),
                "high_conf_accuracy": round(float(hit[hc].mean()), 4) if hc.sum() >= 10 else None,
                "from": str(d.date.min().date()), "to": str(d.date.max().date())}

    def predict(self, symbol, horizon=5):
        r = self.predict_many([symbol], horizons=(horizon,))
        return r.get(symbol)

    def explain(self, symbol, horizon=20, top=4):
        if "LightGBM" not in self.trees:
            return None
        rows = self._rows([symbol])
        if symbol not in rows:
            return None
        x = rows[symbol].iloc[[-1]][self.fc]
        booster = self.trees["LightGBM"][horizon]["trend"].booster_
        contrib = booster.predict(x, pred_contrib=True)[0]
        base, contrib = contrib[-1], contrib[:-1]
        s = pd.Series(contrib, index=self.fc)
        vals = x.iloc[0]
        def fmt(col):
            v = None if pd.isna(vals[col]) else float(vals[col])
            return {"feature": col, "label": describe_feature(col), "impact": round(float(s[col]), 4),
                    "value": format_feature_value(col, v)}
        s = s.drop([c for c in CALENDAR if c in s.index])
        pos = [fmt(c) for c in s.sort_values(ascending=False).index[:top] if s[c] > 0]
        neg = [fmt(c) for c in s.sort_values().index[:top] if s[c] < 0]
        return {"supporting": pos, "opposing": neg, "base_logodds": float(base)}


_instance = None
_inst_lock = threading.Lock()


def get_forecaster() -> Forecaster:
    global _instance
    with _inst_lock:
        if _instance is None:
            from django.conf import settings

            _instance = Forecaster(Path(settings.ARVIA_ARTIFACT_DIR))
        return _instance
