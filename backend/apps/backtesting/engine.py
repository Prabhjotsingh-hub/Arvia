import logging
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
from django.conf import settings
from django.utils import timezone

from apps.backtesting import metrics as M
from apps.backtesting.models import BacktestRun, TrialCounter
from apps.core.exceptions import DomainError, InsufficientDataError
from apps.correlation.services import CorrelationService, peer_signal
from apps.forecasting.services import ForecastService
from apps.fusion.calibration import Calibrator
from apps.fusion.engine import FusionEngine
from apps.marketdata.models import Company
from apps.marketdata.selectors import panel
from apps.sentiment.services import SentimentService

logger = logging.getLogger(__name__)

MODE_WEIGHTS = {
    "fused": None,
    "sentiment_only": {"forecast": 0.0, "sentiment": 1.0, "correlation": 0.0},
    "price_only": {"forecast": 1.0, "sentiment": 0.0, "correlation": 0.0},
    "correlation_only": {"forecast": 0.0, "sentiment": 0.0, "correlation": 1.0},
}


class BacktestEngine:
    def __init__(self, run):
        self.run = run
        self.cfg = settings.ARVIA
        c = run.config
        self.horizon = c.get("horizon", self.cfg["PRIMARY_HORIZON"])
        self.top_k = c.get("top_k", 3)
        self.every = c.get("rebalance_every", self.horizon)
        self.weighting = c.get("weighting", "equal")
        self.long_only = c.get("long_only", True)
        self.capital = float(c.get("initial_capital", 1_000_000))
        self.start = date.fromisoformat(c["start_date"])
        self.end = date.fromisoformat(c["end_date"])
        weights = MODE_WEIGHTS[run.mode]
        self.fusion = FusionEngine(weights=weights, calibrator=Calibrator.identity())
        self.forecast_service = ForecastService()
        self.sentiment_service = SentimentService()
        self.correlation_service = CorrelationService()

    def execute(self):
        self.run.status = BacktestRun.Status.RUNNING
        self.run.started_at = timezone.now()
        self.run.save(update_fields=["status", "started_at", "updated_at"])
        try:
            outcome = self._simulate()
            self.run.metrics = outcome["metrics"]
            self.run.equity_curve = outcome["equity"]
            self.run.calibration = outcome["calibration"]
            self.run.trades_summary = outcome["trades"]
            self.run.status = BacktestRun.Status.SUCCESS
            self.run.error = ""
        except Exception as exc:
            logger.exception("backtest %s failed", self.run.pk)
            self.run.status = BacktestRun.Status.FAILED
            self.run.error = str(exc)
        self.run.finished_at = timezone.now()
        self.run.save()
        return self.run

    def _universe(self):
        queryset = Company.objects.filter(is_active=True)
        symbols = self.run.symbols
        queryset = queryset.filter(symbol__in=symbols) if symbols else queryset.filter(is_pilot=True)
        companies = list(queryset)
        if len(companies) < 2:
            raise InsufficientDataError("Backtest needs at least two companies with price data.")
        return companies

    def _signal_for(self, company, t, digest_cache, forecasts, snapshot_result):
        forecast = forecasts[company.symbol]
        digest = self.sentiment_service.compute_digest(company, t)
        peer_value, peers_used, peers = (0.0, 0, [])
        if snapshot_result is not None:
            signals = {s: f.prob_up - f.prob_down for s, f in forecasts.items()}
            peer_value, peers_used, peers = peer_signal(company.symbol, snapshot_result.peers, signals)
        correlation = {
            "value": peer_value,
            "peers_used": peers_used,
            "peers": peers,
            "avg_correlation": snapshot_result.avg_correlation if snapshot_result is not None else None,
            "breakdown": False,
        }
        return self.fusion.fuse(forecast=forecast, digest=digest, correlation=correlation, staleness={}, horizon=self.horizon)

    def _cost_bps(self, company):
        return self.cfg["COST_BPS"].get(company.exchange, 10) / 10_000.0

    @staticmethod
    def _slippage(trade_value, adv):
        if adv <= 0 or math.isnan(adv):
            return 0.005
        return min(0.005, 0.0005 + 0.001 * trade_value / adv)

    def _weights(self, selected, closes, t):
        if len(selected) == 1 or self.weighting == "equal":
            return {s: 1.0 / len(selected) for s in selected}
        history = np.log(closes[selected].loc[:t]).diff().dropna().tail(120)
        if len(history) < 30:
            return {s: 1.0 / len(selected) for s in selected}
        if self.weighting == "inverse_vol":
            inv = 1.0 / history.std().replace(0, np.nan).fillna(history.std().mean())
            inv = inv / inv.sum()
            return inv.to_dict()
        if self.weighting == "hrp":
            return M.hrp_weights(history.cov()).to_dict()
        return {s: 1.0 / len(selected) for s in selected}

    def _simulate(self):
        companies = self._universe()
        by_symbol = {c.symbol: c for c in companies}
        warmup = self.start - timedelta(days=int(self.cfg["FEATURE_LOOKBACK_ROWS"] * 1.6))
        horizon_pad = self.end + timedelta(days=self.every * 3 + 10)
        frames = panel(companies, start=warmup, end=horizon_pad, fields=("open", "close", "volume"))
        opens, closes, volumes = frames["open"], frames["close"], frames["volume"]
        if opens.empty:
            raise InsufficientDataError("No price history stored for the requested universe.")
        trading_days = opens.index[(opens.index >= pd.Timestamp(self.start)) & (opens.index <= pd.Timestamp(self.end))]
        if len(trading_days) < self.every * 3:
            raise InsufficientDataError("Backtest window too short for the requested rebalance interval.")
        signal_days = trading_days[:: self.every]
        adv = (closes * volumes).rolling(20).mean()
        period_returns, period_dates, equity = [], [], [self.capital]
        capital = self.capital
        confidences, hits = [], []
        trades = 0
        turnover_total = 0.0
        prev_weights = {}
        position_log = []
        for i, t_ts in enumerate(signal_days[:-1]):
            t = t_ts.date()
            entry_pos = opens.index.get_indexer([t_ts])[0] + 1
            exit_ts = signal_days[i + 1]
            exit_pos = opens.index.get_indexer([exit_ts])[0] + 1
            if exit_pos >= len(opens):
                break
            entry_day, exit_day = opens.index[entry_pos], opens.index[exit_pos]
            forecasts = {}
            for company in companies:
                try:
                    forecasts[company.symbol] = self.forecast_service.compute(company, self.horizon, t)
                except InsufficientDataError:
                    continue
            if len(forecasts) < 2:
                continue
            active = [by_symbol[s] for s in forecasts]
            try:
                snapshot_result = self.correlation_service.build(active, as_of=t)
            except InsufficientDataError:
                snapshot_result = None
            scored = []
            for company in active:
                output = self._signal_for(company, t, {}, forecasts, snapshot_result)
                entry_price = opens.at[entry_day, company.symbol]
                exit_price = opens.at[exit_day, company.symbol]
                if np.isnan(entry_price) or np.isnan(exit_price) or entry_price <= 0:
                    continue
                realized = exit_price / entry_price - 1
                if output.direction != 0:
                    confidences.append(output.confidence)
                    hits.append(1.0 if output.direction * realized > 0 else 0.0)
                scored.append((company, output, realized))
            candidates = [
                (c, o, r) for c, o, r in scored
                if (o.direction == 1) or (o.direction == -1 and not self.long_only)
            ]
            candidates.sort(key=lambda x: abs(x[1].score) * x[1].confidence, reverse=True)
            selected = candidates[: self.top_k]
            if not selected:
                period_returns.append(0.0)
                period_dates.append(exit_day)
                equity.append(capital)
                prev_weights = {}
                continue
            symbols = [c.symbol for c, _, _ in selected]
            weights = self._weights(symbols, closes, t_ts)
            gross = 0.0
            cost = 0.0
            for company, output, realized in selected:
                w = weights[company.symbol]
                gross += w * output.direction * realized
                notional = capital * w
                adv_value = adv.at[t_ts, company.symbol] if company.symbol in adv.columns else np.nan
                per_side = self._cost_bps(company) + self._slippage(notional, adv_value)
                cost += w * per_side * 2
                trades += 2
                position_log.append(
                    {"date": t.isoformat(), "symbol": company.symbol, "direction": output.direction, "weight": round(w, 4),
                     "realized": round(realized, 5), "confidence": round(output.confidence, 4)}
                )
            net = gross - cost
            all_symbols = set(weights) | set(prev_weights)
            turnover_total += sum(abs(weights.get(s, 0) - prev_weights.get(s, 0)) for s in all_symbols)
            prev_weights = weights
            capital *= 1 + net
            period_returns.append(net)
            period_dates.append(exit_day)
            equity.append(capital)
        if len(period_returns) < 6:
            raise InsufficientDataError("Too few completed rebalance periods to compute statistics.")
        ppy = 252.0 / self.every
        returns = np.array(period_returns)
        equity_arr = np.array(equity)
        dsr = M.deflated_sharpe(returns, self.run.trial_number)
        bootstrap = M.bootstrap_sharpe(returns, ppy, resamples=self.cfg["BOOTSTRAP_RESAMPLES"], mean_block=max(2, int(round(len(returns) ** (1 / 3)))))
        cpcv = M.cpcv_distribution(returns, ppy, purge=max(1, self.horizon // self.every))
        calibration = M.calibration_bins(confidences, hits)
        metrics = {
            "total_return": float(equity_arr[-1] / equity_arr[0] - 1),
            "cagr": M.cagr(equity_arr, ppy),
            "sharpe": M.sharpe(returns, ppy),
            "sortino": M.sortino(returns, ppy),
            "max_drawdown": M.max_drawdown(equity_arr),
            "hit_rate": float((returns > 0).mean()),
            "directional_accuracy": float(np.mean(hits)) if hits else 0.0,
            "n_periods": int(len(returns)),
            "n_trades": int(trades),
            "avg_turnover": float(turnover_total / max(len(returns), 1)),
            "psr": dsr["psr"],
            "dsr": dsr["dsr"],
            "dsr_detail": dsr,
            "sharpe_bootstrap": bootstrap,
            "cpcv": cpcv,
            "ece": calibration["ece"],
            "brier": calibration["brier"],
            "trial_number": self.run.trial_number,
        }
        curve = [{"date": d.date().isoformat(), "equity": float(e)} for d, e in zip(period_dates, equity_arr[1:])]
        return {
            "metrics": metrics,
            "equity": curve,
            "calibration": calibration,
            "trades": {"count": trades, "positions": position_log[-200:]},
        }


def create_run(*, organization, user, name, mode, config, symbols, group_id=None):
    return BacktestRun.objects.create(
        organization=organization,
        created_by=user,
        name=name,
        mode=mode,
        config=config,
        symbols=symbols,
        group_id=group_id,
        trial_number=TrialCounter.next(),
    )
