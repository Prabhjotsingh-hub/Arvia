import math
from dataclasses import dataclass, field

from django.conf import settings

from apps.core.utils import clamp
from apps.fusion.calibration import Calibrator
from apps.fusion.disclosure import assert_non_advisory

MITIGATIONS = {
    "VOLATILITY": "Review the brief against wider uncertainty ranges and shorter refresh intervals while realized volatility is elevated.",
    "REGIME": "Cross-check the view against regime-specific historical behaviour before relying on the confidence figure.",
    "DISAGREEMENT": "Examine each module separately and document which signal the analyst weights most heavily and why.",
    "MODEL_UNCERTAINTY": "Treat the figure as one input among several and compare with independent research sources.",
    "STALE_DATA": "Refresh the affected data feed and regenerate the brief before it is circulated.",
    "NEWS_COVERAGE": "Supplement the sentiment module with manual reading of primary disclosures and filings.",
    "CONCENTRATION": "Assess exposure across highly correlated names at the portfolio level rather than name by name.",
    "LOW_CONFIDENCE": "Escalate for senior analyst review; low model agreement should not be presented as a strong signal.",
}


@dataclass
class ModuleSignal:
    name: str
    value: float
    confidence: float
    available: bool
    stale: bool = False
    detail: dict = field(default_factory=dict)


@dataclass
class FusionOutput:
    direction: int
    label: str
    score: float
    confidence: float
    raw_confidence: float
    band: str
    reasoning: list
    risks: list
    mitigations: list
    components: dict
    max_risk_severity: int


class FusionEngine:
    def __init__(self, weights=None, neutral_band=None, calibrator=None):
        cfg = settings.ARVIA
        self.cfg = cfg
        self.weights = dict(weights or cfg["FUSION_WEIGHTS"])
        self.neutral_band = cfg["NEUTRAL_BAND"] if neutral_band is None else neutral_band
        self.calibrator = calibrator if calibrator is not None else Calibrator.load()

    def forecast_signal(self, forecast, stale):
        return ModuleSignal(
            "forecast",
            clamp(forecast.prob_up - forecast.prob_down),
            clamp(forecast.agreement, 0, 1),
            True,
            stale,
            {
                "prob_up": forecast.prob_up,
                "prob_down": forecast.prob_down,
                "expected_return": forecast.expected_return,
                "n_models": forecast.n_models,
                "agreement": forecast.agreement,
            },
        )

    def sentiment_signal(self, digest, stale):
        if digest is None or digest.n_items == 0:
            return ModuleSignal("sentiment", 0.0, 0.0, False, stale, {"n_items": 0})
        coverage = min(1.0, digest.n_items / self.cfg["MIN_NEWS_ITEMS"])
        confidence = coverage * (1 - 0.5 * digest.flip_rate)
        return ModuleSignal(
            "sentiment",
            clamp(math.tanh(2 * digest.weighted_score)),
            clamp(confidence, 0, 1),
            True,
            stale,
            {
                "weighted_score": digest.weighted_score,
                "n_items": digest.n_items,
                "positive_share": digest.positive_share,
                "negative_share": digest.negative_share,
                "flip_rate": digest.flip_rate,
                "lookback_days": digest.lookback_days,
            },
        )

    def correlation_signal(self, correlation, stale):
        if not correlation or correlation.get("peers_used", 0) == 0:
            return ModuleSignal("correlation", 0.0, 0.0, False, stale, {"peers_used": 0})
        return ModuleSignal(
            "correlation",
            clamp(correlation["value"]),
            clamp(correlation["peers_used"] / 2.0, 0, 1),
            True,
            stale,
            {"peers_used": correlation["peers_used"], "peers": correlation.get("peers", []), "avg_correlation": correlation.get("avg_correlation"), "breakdown": correlation.get("breakdown", False)},
        )

    def fuse(self, *, forecast, digest, correlation, staleness, horizon):
        price_stale = bool(staleness.get("price_stale"))
        news_stale = bool(staleness.get("news_stale"))
        signals = [
            self.forecast_signal(forecast, price_stale),
            self.sentiment_signal(digest, news_stale),
            self.correlation_signal(correlation, price_stale),
        ]
        effective = {}
        for s in signals:
            base = self.weights.get(s.name, 0.0)
            if s.available and base > 0:
                effective[s.name] = base * max(s.confidence, 0.15) * (0.5 if s.stale else 1.0)
            else:
                effective[s.name] = 0.0
        total = sum(effective.values())
        score = sum(effective[s.name] * s.value for s in signals) / total if total > 0 else 0.0
        direction = 1 if score > self.neutral_band else -1 if score < -self.neutral_band else 0
        active = [s for s in signals if effective[s.name] > 0]
        if active:
            if direction == 0:
                module_agreement = 1 - sum(effective[s.name] * abs(s.value) for s in active) / total
            else:
                module_agreement = sum(
                    effective[s.name] for s in active if (s.value > 0.05 and direction == 1) or (s.value < -0.05 and direction == -1)
                ) / total
        else:
            module_agreement = 0.0
        base_total = sum(self.weights.values()) or 1.0
        coverage = sum(self.weights.get(s.name, 0) for s in signals if s.available) / base_total
        stale_count = sum(1 for s in active if s.stale)
        stale_factor = max(0.4, 1 - 0.15 * stale_count)
        raw = (
            0.45 * clamp(forecast.agreement, 0, 1)
            + 0.35 * clamp(module_agreement, 0, 1)
            + 0.20 * min(1.0, abs(score) / 0.5)
        )
        raw *= (0.6 + 0.4 * coverage) * stale_factor
        raw = clamp(raw, 0, 1)
        confidence = clamp(self.calibrator(raw), 0.01, 0.99)
        band = "HIGH" if confidence >= 0.7 else "MEDIUM" if confidence >= 0.45 else "LOW"
        label = {1: "BULLISH", -1: "BEARISH", 0: "NEUTRAL"}[direction]
        reasoning = self._reasoning(signals, effective, total, forecast, digest, horizon)
        risks = self._risks(signals, forecast, digest, correlation, staleness, confidence, module_agreement, horizon)
        mitigations = self._mitigations(risks)
        texts = [r["statement"] for r in reasoning] + [r["statement"] for r in risks] + [m["statement"] for m in mitigations]
        assert_non_advisory(*texts)
        components = {
            s.name: {
                "value": round(s.value, 4),
                "confidence": round(s.confidence, 4),
                "available": s.available,
                "stale": s.stale,
                "base_weight": self.weights.get(s.name, 0.0),
                "effective_weight": round(effective[s.name] / total, 4) if total > 0 else 0.0,
                "detail": s.detail,
            }
            for s in signals
        }
        components["_meta"] = {
            "module_agreement": round(module_agreement, 4),
            "coverage": round(coverage, 4),
            "stale_factor": round(stale_factor, 4),
            "neutral_band": self.neutral_band,
        }
        return FusionOutput(
            direction=direction,
            label=label,
            score=score,
            confidence=confidence,
            raw_confidence=raw,
            band=band,
            reasoning=reasoning,
            risks=risks,
            mitigations=mitigations,
            components=components,
            max_risk_severity=max((r["severity"] for r in risks), default=0),
        )

    def _reasoning(self, signals, effective, total, forecast, digest, horizon):
        items = []
        by_name = {s.name: s for s in signals}
        f = by_name["forecast"]
        items.append(
            {
                "module": "forecast",
                "statement": (
                    f"An ensemble of {forecast.n_models} model(s) assigns {forecast.prob_up:.0%} probability to a rise and "
                    f"{forecast.prob_down:.0%} to a decline over {horizon} trading days, with an expected move of "
                    f"{forecast.expected_return:+.2%} and {forecast.agreement:.0%} model agreement."
                ),
                "weight": round(effective["forecast"] / total, 4) if total else 0.0,
                "contribution": round(effective["forecast"] * f.value / total, 4) if total else 0.0,
            }
        )
        s = by_name["sentiment"]
        if s.available:
            statement = (
                f"Recency-weighted news sentiment over the last {digest.lookback_days} days is {digest.weighted_score:+.2f} "
                f"across {digest.n_items} items ({digest.positive_share:.0%} positive, {digest.negative_share:.0%} negative)."
            )
        else:
            statement = "No scored news was available in the lookback window, so the sentiment module did not contribute."
        items.append(
            {
                "module": "sentiment",
                "statement": statement,
                "weight": round(effective["sentiment"] / total, 4) if total else 0.0,
                "contribution": round(effective["sentiment"] * s.value / total, 4) if total else 0.0,
            }
        )
        c = by_name["correlation"]
        if c.available:
            names = ", ".join(p["peer"] for p in c.detail.get("peers", [])) or "peers"
            statement = f"Correlated peers ({names}) imply a sector-linked signal of {c.value:+.2f}."
        else:
            statement = "Peer forecasts were unavailable, so the correlation module did not contribute."
        items.append(
            {
                "module": "correlation",
                "statement": statement,
                "weight": round(effective["correlation"] / total, 4) if total else 0.0,
                "contribution": round(effective["correlation"] * c.value / total, 4) if total else 0.0,
            }
        )
        items.append(
            {
                "module": "regime",
                "statement": f"Index-relative volatility regime is classified as {forecast.regime.replace('_', ' ')}.",
                "weight": 0.0,
                "contribution": 0.0,
            }
        )
        return items

    def _risks(self, signals, forecast, digest, correlation, staleness, confidence, module_agreement, horizon):
        risks = []
        threshold = 0.30 * math.sqrt(horizon / 252)
        if forecast.volatility > threshold:
            severity = min(5, max(2, math.ceil(forecast.volatility / threshold * 2.5)))
            risks.append(
                {
                    "code": "VOLATILITY",
                    "category": "market",
                    "severity": severity,
                    "statement": f"Expected {horizon}-day volatility of {forecast.volatility:.1%} exceeds the reference level of {threshold:.1%}.",
                }
            )
        if forecast.regime == "high_vol_bear":
            risks.append(
                {"code": "REGIME", "category": "market", "severity": 4, "statement": "The instrument sits in a high-volatility, bearish-leaning regime where model behaviour is historically less stable."}
            )
        values = [s.value for s in signals if s.available]
        if values and max(values) > 0.15 and min(values) < -0.15:
            risks.append(
                {"code": "DISAGREEMENT", "category": "model", "severity": 4, "statement": "Forecast, sentiment and correlation modules point in opposing directions."}
            )
        elif forecast.agreement < 0.6:
            risks.append(
                {"code": "DISAGREEMENT", "category": "model", "severity": 3, "statement": f"Model agreement within the forecast ensemble is only {forecast.agreement:.0%}."}
            )
        if forecast.n_models < 2:
            risks.append(
                {"code": "MODEL_UNCERTAINTY", "category": "model", "severity": 3, "statement": "The forecast relies on a single model, so ensemble agreement cannot be assessed independently."}
            )
        else:
            risks.append(
                {"code": "MODEL_UNCERTAINTY", "category": "model", "severity": 2, "statement": "All outputs are statistical estimates and remain subject to model error."}
            )
        if staleness.get("price_stale"):
            risks.append(
                {"code": "STALE_DATA", "category": "data", "severity": 4, "statement": f"Price data is stale (last bar {staleness.get('price_last_date')})."}
            )
        if staleness.get("news_stale"):
            risks.append(
                {"code": "STALE_DATA", "category": "data", "severity": 3, "statement": "News data has not refreshed within the expected window."}
            )
        if digest is None or digest.n_items < self.cfg["MIN_NEWS_ITEMS"]:
            count = 0 if digest is None else digest.n_items
            risks.append(
                {"code": "NEWS_COVERAGE", "category": "data", "severity": 2, "statement": f"Only {count} scored news items support the sentiment signal."}
            )
        if correlation and correlation.get("avg_correlation") is not None and correlation["avg_correlation"] > 0.7:
            risks.append(
                {"code": "CONCENTRATION", "category": "portfolio", "severity": 3, "statement": f"Average pairwise correlation in the universe is {correlation['avg_correlation']:.2f}, which limits diversification."}
            )
        if correlation and correlation.get("breakdown"):
            risks.append(
                {"code": "CONCENTRATION", "category": "portfolio", "severity": 3, "statement": "Cross-asset correlation shifted sharply versus the prior snapshot."}
            )
        if confidence < 0.45:
            risks.append(
                {"code": "LOW_CONFIDENCE", "category": "model", "severity": 2, "statement": f"Calibrated confidence is low at {confidence:.0%}."}
            )
        risks.sort(key=lambda r: r["severity"], reverse=True)
        return risks

    def _mitigations(self, risks):
        seen, output = set(), []
        for risk in risks:
            code = risk["code"]
            if code in seen or code not in MITIGATIONS:
                continue
            seen.add(code)
            output.append({"code": code, "statement": MITIGATIONS[code]})
        return output
