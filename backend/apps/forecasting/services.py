import hashlib
import logging
import math
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from django.conf import settings
from django.db import transaction

from apps.core.exceptions import InsufficientDataError
from apps.forecasting.adapters import ADAPTERS, BaselineAdapter
from apps.forecasting.features import build_features, current_regime
from apps.forecasting.models import Forecast, ModelPrediction, ModelVersion
from apps.marketdata.selectors import price_frame

logger = logging.getLogger(__name__)

LABELS = {1: "UP", 0: "FLAT", -1: "DOWN"}


@dataclass
class PredictionRecord:
    label: str
    version: object
    prob_up: float
    prob_hold: float
    prob_down: float
    expected_return: float
    volatility: float
    price_target: float
    weight: float
    latency_ms: float


@dataclass
class ForecastResult:
    company: object
    as_of: object
    horizon: int
    direction: int
    prob_up: float
    prob_hold: float
    prob_down: float
    expected_return: float
    volatility: float
    price_target: float
    last_close: float
    agreement: float
    n_models: int
    regime: str
    regime_score: float
    latency_ms: float
    last_bar_date: object
    predictions: list = field(default_factory=list)

    @property
    def label(self):
        return LABELS[self.direction]

    @property
    def models_used(self):
        return [p.label for p in self.predictions]


class ForecastService:
    _cache = {}
    _lock = threading.Lock()

    def _fingerprint(self, version):
        path = Path(version.artifact_path) if version.artifact_path else None
        if path and path.exists():
            stat = path.stat()
            return f"{version.pk}:{stat.st_mtime_ns}:{stat.st_size}"
        return f"{version.pk}:{version.updated_at.isoformat()}"

    def _adapter(self, version):
        key = self._fingerprint(version)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        try:
            adapter = ADAPTERS[version.runtime](version)
        except Exception as exc:
            logger.exception("failed to load model %s: %s", version, exc)
            adapter = None
        with self._lock:
            self._cache[key] = adapter
        return adapter

    def active_versions(self, company, horizon):
        return list(
            ModelVersion.objects.filter(is_active=True, horizon=horizon, market=company.market)
        )

    @staticmethod
    def _weight(version):
        metrics = version.metrics or {}
        accuracy = float(metrics.get("directional_accuracy", 0.5))
        sharpe = float(metrics.get("val_sharpe", 0.0))
        quality = 1 + max(accuracy - 0.5, 0) * 10 + max(min(sharpe, 3), 0) * 0.25
        return max(version.weight, 0.01) * quality

    def compute(self, company, horizon=None, as_of=None):
        cfg = settings.ARVIA
        horizon = horizon or cfg["PRIMARY_HORIZON"]
        started = time.perf_counter()
        frame = price_frame(company, end=as_of, rows=cfg["FEATURE_LOOKBACK_ROWS"])
        if len(frame) < cfg["MIN_FEATURE_ROWS"]:
            raise InsufficientDataError(f"{company.symbol}: {len(frame)} price rows, need {cfg['MIN_FEATURE_ROWS']}")
        features = build_features(frame)
        last_close = float(frame["close"].iloc[-1])
        regime, regime_score = current_regime(features)
        versions = self.active_versions(company, horizon)
        runnable = []
        for version in versions:
            adapter = self._adapter(version)
            if adapter is not None:
                runnable.append((version, adapter))
        if not runnable:
            baseline = ModelVersion(name="rule-baseline", version_tag="v1", family="baseline", runtime="baseline", horizon=horizon, market=company.market)
            runnable = [(baseline, BaselineAdapter(baseline))]
        records = []
        for version, adapter in runnable:
            t0 = time.perf_counter()
            try:
                out = adapter.predict(features, last_close)
            except Exception as exc:
                logger.warning("model %s failed for %s: %s", version, company.symbol, exc)
                continue
            records.append(
                PredictionRecord(
                    label=f"{version.name}:{version.version_tag}",
                    version=version if version.pk and not version._state.adding else None,
                    prob_up=out.prob_up,
                    prob_hold=out.prob_hold,
                    prob_down=out.prob_down,
                    expected_return=out.expected_return,
                    volatility=out.volatility,
                    price_target=out.price_target,
                    weight=self._weight(version),
                    latency_ms=(time.perf_counter() - t0) * 1000,
                )
            )
        if not records:
            raise InsufficientDataError(f"{company.symbol}: no model produced a prediction")
        return self._aggregate(company, as_of, horizon, records, last_close, regime, regime_score, frame.index[-1].date(), started)

    def _aggregate(self, company, as_of, horizon, records, last_close, regime, regime_score, last_bar, started):
        weights = np.array([r.weight for r in records], dtype=float)
        weights = weights / weights.sum()
        probs = np.array([[r.prob_down, r.prob_hold, r.prob_up] for r in records])
        blended = (weights[:, None] * probs).sum(axis=0)
        index = int(np.argmax(blended))
        direction = {0: -1, 1: 0, 2: 1}[index]
        votes = np.argmax(probs, axis=1)
        vote_share = float(weights[votes == index].sum())
        coverage = 0.6 + 0.4 * min(1.0, len(records) / 3)
        agreement = vote_share * coverage
        expected = float((weights * np.array([r.expected_return for r in records])).sum())
        volatility = float((weights * np.array([r.volatility for r in records])).sum())
        target = float((weights * np.array([r.price_target for r in records])).sum())
        return ForecastResult(
            company=company,
            as_of=as_of,
            horizon=horizon,
            direction=direction,
            prob_up=float(blended[2]),
            prob_hold=float(blended[1]),
            prob_down=float(blended[0]),
            expected_return=expected,
            volatility=volatility,
            price_target=target,
            last_close=last_close,
            agreement=agreement,
            n_models=len(records),
            regime=regime,
            regime_score=regime_score,
            latency_ms=(time.perf_counter() - started) * 1000,
            last_bar_date=last_bar,
            predictions=records,
        )

    @transaction.atomic
    def persist(self, result):
        forecast, _ = Forecast.objects.update_or_create(
            company=result.company,
            as_of=result.as_of,
            horizon=result.horizon,
            defaults={
                "direction": result.direction,
                "label": result.label,
                "prob_up": result.prob_up,
                "prob_hold": result.prob_hold,
                "prob_down": result.prob_down,
                "expected_return": result.expected_return,
                "volatility": result.volatility,
                "price_target": result.price_target,
                "last_close": result.last_close,
                "agreement": result.agreement,
                "n_models": result.n_models,
                "regime": result.regime,
                "regime_score": result.regime_score,
                "latency_ms": result.latency_ms,
                "last_bar_date": result.last_bar_date,
                "models_used": result.models_used,
            },
        )
        forecast.predictions.all().delete()
        ModelPrediction.objects.bulk_create(
            [
                ModelPrediction(
                    forecast=forecast,
                    model_version=p.version,
                    model_label=p.label,
                    prob_up=p.prob_up,
                    prob_hold=p.prob_hold,
                    prob_down=p.prob_down,
                    expected_return=p.expected_return,
                    volatility=p.volatility,
                    price_target=p.price_target,
                    weight=p.weight,
                    latency_ms=p.latency_ms,
                )
                for p in result.predictions
            ]
        )
        return forecast

    def forecast(self, company, horizon=None, as_of=None, persist=True):
        from django.utils import timezone

        as_of = as_of or timezone.localdate()
        result = self.compute(company, horizon, as_of)
        return self.persist(result) if persist else result

    @staticmethod
    def sha256_of(path):
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
