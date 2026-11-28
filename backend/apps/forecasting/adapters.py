import importlib
import logging
import math
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np
from django.conf import settings

from apps.core.utils import clamp, sigmoid
from apps.forecasting.features import FEATURE_COLUMNS

logger = logging.getLogger(__name__)


@dataclass
class HeadOutputs:
    prob_down: float
    prob_hold: float
    prob_up: float
    expected_return: float
    volatility: float
    price_target: float


class BaseAdapter(ABC):
    def __init__(self, version):
        self.version = version
        self.horizon = version.horizon

    @abstractmethod
    def predict(self, features, last_close):
        ...

    def _normalise(self, down, hold, up):
        total = down + hold + up
        if total <= 0:
            return 1 / 3, 1 / 3, 1 / 3
        return down / total, hold / total, up / total


class BaselineAdapter(BaseAdapter):
    def predict(self, features, last_close):
        row = features.ffill().iloc[-1]
        horizon_vol = max(float(row["rv_20"]) if not math.isnan(row["rv_20"]) else 0.25, 0.05) * math.sqrt(self.horizon / 252)
        momentum = float(row["ret_20"]) if not math.isnan(row["ret_20"]) else 0.0
        z_momentum = clamp(momentum / (horizon_vol * math.sqrt(max(20 / self.horizon, 1))), -4, 4)
        atr = float(row["atr_norm"]) if not math.isnan(row["atr_norm"]) and row["atr_norm"] > 0 else 0.01
        macd = clamp(float(row["ppo_hist"]) / atr if not math.isnan(row["ppo_hist"]) else 0.0, -3, 3)
        rsi_value = float(row["rsi_14"]) if not math.isnan(row["rsi_14"]) else 0.5
        rsi_term = 0.0
        if rsi_value > 0.7:
            rsi_term = -(rsi_value - 0.7) / 0.3
        elif rsi_value < 0.3:
            rsi_term = (0.3 - rsi_value) / 0.3
        score = 0.5 * math.tanh(z_momentum / 2) + 0.3 * math.tanh(macd) + 0.2 * rsi_term
        score = clamp(score)
        hold = 0.5 * math.exp(-((score / 0.25) ** 2))
        up = (1 - hold) * sigmoid(4 * score)
        down = 1 - hold - up
        expected = score * horizon_vol * 0.5
        return HeadOutputs(down, hold, up, expected, horizon_vol, last_close * math.exp(expected))


class TorchAdapter(BaseAdapter):
    def __init__(self, version):
        super().__init__(version)
        import torch

        self.torch = torch
        cfg = version.config
        repo = str(settings.ARVIA["MODELS_REPO_PATH"])
        if repo not in sys.path:
            sys.path.insert(0, repo)
        module = importlib.import_module(cfg.get("architectures_module", "models.architectures"))
        registry = getattr(module, cfg.get("registry_name", "DL_MODEL_REGISTRY"))
        builder = registry[cfg.get("registry_key", version.family)]
        self.device = torch.device(settings.ARVIA["DEVICE"])
        model = builder(**cfg.get("model_kwargs", {}))
        state = torch.load(version.artifact_path, map_location=self.device, weights_only=False)
        if isinstance(state, dict):
            state = state.get("model_state_dict") or state.get("state_dict") or state
        if hasattr(state, "state_dict"):
            state = state.state_dict()
        model.load_state_dict(state, strict=cfg.get("strict", False))
        self.model = model.to(self.device).eval()
        self.seq_len = cfg.get("seq_len", 60)
        self.columns = cfg.get("feature_columns") or FEATURE_COLUMNS
        self.scaler = cfg.get("scaler")
        self.class_order = cfg.get("class_order", ["down", "hold", "up"])
        self.price_mode = cfg.get("price_mode", "price")

    def _window(self, features):
        frame = features[self.columns].iloc[-self.seq_len :].ffill().bfill().fillna(0.0)
        values = frame.to_numpy(dtype=np.float32)
        if len(values) < self.seq_len:
            pad = np.repeat(values[:1], self.seq_len - len(values), axis=0)
            values = np.vstack([pad, values])
        if self.scaler:
            mean = np.asarray(self.scaler["mean"], dtype=np.float32)
            std = np.asarray(self.scaler["std"], dtype=np.float32)
            std[std == 0] = 1.0
            return (values - mean) / std
        std = values.std(axis=0)
        std[std == 0] = 1.0
        return (values - values.mean(axis=0)) / std

    def predict(self, features, last_close):
        tensor = self.torch.from_numpy(self._window(features)).unsqueeze(0).to(self.device)
        with self.torch.inference_mode():
            output = self.model(tensor)
        return self._decode(output, last_close)

    def _decode(self, output, last_close):
        if isinstance(output, dict):
            trend, ret, vol, price = (output.get(k) for k in ("trend", "return", "vol", "price"))
        else:
            trend, ret, vol, price = list(output)[:4]
        probs = self.torch.softmax(trend, dim=-1)[0].detach().cpu().numpy()
        mapping = dict(zip(self.class_order, probs.tolist()))
        down, hold, up = self._normalise(mapping.get("down", 0), mapping.get("hold", 0), mapping.get("up", 0))
        expected = float(ret.reshape(-1)[0].item())
        volatility = abs(float(vol.reshape(-1)[0].item()))
        raw_price = float(price.reshape(-1)[0].item())
        target = last_close * math.exp(raw_price) if self.price_mode == "log_return" else raw_price
        return HeadOutputs(down, hold, up, expected, volatility, target)


class GBDTAdapter(BaseAdapter):
    def __init__(self, version):
        super().__init__(version)
        import joblib

        bundle = joblib.load(version.artifact_path)
        self.heads = bundle if isinstance(bundle, dict) else {"trend": bundle}
        cfg = version.config
        self.columns = cfg.get("feature_columns") or FEATURE_COLUMNS
        self.class_order = cfg.get("class_order", ["down", "hold", "up"])

    def predict(self, features, last_close):
        row = features[self.columns].ffill().bfill().fillna(0.0).iloc[[-1]].to_numpy(dtype=np.float32)
        classifier = self.heads["trend"]
        proba = classifier.predict_proba(row)[0]
        classes = [int(c) for c in getattr(classifier, "classes_", range(len(proba)))]
        mapping = {self.class_order[c]: float(p) for c, p in zip(classes, proba) if c < len(self.class_order)}
        down, hold, up = self._normalise(mapping.get("down", 0), mapping.get("hold", 0), mapping.get("up", 0))
        expected = float(self.heads["return"].predict(row)[0]) if "return" in self.heads else (up - down) * 0.01
        volatility = abs(float(self.heads["vol"].predict(row)[0])) if "vol" in self.heads else 0.02
        target = float(self.heads["price"].predict(row)[0]) if "price" in self.heads else last_close * math.exp(expected)
        return HeadOutputs(down, hold, up, expected, volatility, target)


ADAPTERS = {"torch": TorchAdapter, "gbdt": GBDTAdapter, "baseline": BaselineAdapter}
