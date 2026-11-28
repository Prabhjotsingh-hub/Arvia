from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from django.conf import settings
from django.db import transaction

from apps.core.exceptions import InsufficientDataError
from apps.core.utils import canonical_hash, clamp
from apps.correlation.models import CorrelationSnapshot, PeerCorrelation
from apps.marketdata.selectors import close_matrix


@dataclass
class CorrelationResult:
    as_of: object
    window: int
    method: str
    universe_hash: str
    symbols: list
    matrix: pd.DataFrame
    sector_matrix: dict
    avg_correlation: float
    breakdown_flag: bool
    shrinkage: float
    peers: dict = field(default_factory=dict)
    sectors: dict = field(default_factory=dict)


class CorrelationService:
    def build(self, companies, as_of=None, window=None, method="pearson", previous_avg=None):
        cfg = settings.ARVIA
        window = window or cfg["CORR_WINDOW"]
        companies = list(companies)
        if len(companies) < 2:
            raise InsufficientDataError("Correlation needs at least two companies.")
        closes = close_matrix(companies, end=as_of, rows=window + 30)
        if closes.empty:
            raise InsufficientDataError("No price data for correlation universe.")
        returns = np.log(closes).diff().iloc[1:].tail(window)
        returns = returns.dropna(axis=1, thresh=int(len(returns) * 0.8))
        if returns.shape[1] < 2 or len(returns) < 30:
            raise InsufficientDataError("Insufficient overlapping history for correlation.")
        filled = returns.fillna(0.0)
        shrinkage = 0.0
        if cfg["CORR_SHRINKAGE"] and method == "pearson":
            from sklearn.covariance import LedoitWolf

            estimator = LedoitWolf().fit(filled.values)
            cov = estimator.covariance_
            std = np.sqrt(np.diag(cov))
            corr_values = cov / np.outer(std, std)
            matrix = pd.DataFrame(corr_values, index=filled.columns, columns=filled.columns)
            shrinkage = float(estimator.shrinkage_)
        else:
            matrix = returns.corr(method=method)
        matrix = matrix.clip(-1, 1).fillna(0.0)
        symbols = list(matrix.columns)
        sectors = {c.symbol: c.sector for c in companies if c.symbol in symbols}
        upper = matrix.values[np.triu_indices(len(symbols), k=1)]
        avg = float(upper.mean()) if len(upper) else 0.0
        universe_hash = canonical_hash(sorted(symbols))
        breakdown = previous_avg is not None and abs(avg - previous_avg) > cfg["CORR_BREAKDOWN_DELTA"]
        peers = {}
        top_n = cfg["CORR_TOP_PEERS"]
        for symbol in symbols:
            row = matrix.loc[symbol].drop(symbol).sort_values(ascending=False)
            peers[symbol] = [(peer, float(value)) for peer, value in row.head(top_n).items()]
        sector_matrix = self._sector_matrix(matrix, sectors)
        return CorrelationResult(
            as_of=as_of,
            window=window,
            method=method,
            universe_hash=universe_hash,
            symbols=symbols,
            matrix=matrix,
            sector_matrix=sector_matrix,
            avg_correlation=avg,
            breakdown_flag=breakdown,
            shrinkage=shrinkage,
            peers=peers,
            sectors=sectors,
        )

    @staticmethod
    def _sector_matrix(matrix, sectors):
        names = sorted(set(sectors.values()))
        output = {a: {} for a in names}
        for a in names:
            for b in names:
                members_a = [s for s, sec in sectors.items() if sec == a]
                members_b = [s for s, sec in sectors.items() if sec == b]
                values = [
                    matrix.loc[x, y] for x in members_a for y in members_b if x != y
                ]
                output[a][b] = float(np.mean(values)) if values else 1.0 if a == b else 0.0
        return output

    @transaction.atomic
    def persist(self, result, companies):
        by_symbol = {c.symbol: c for c in companies}
        previous = (
            CorrelationSnapshot.objects.filter(universe_hash=result.universe_hash, window=result.window, method=result.method, as_of__lt=result.as_of)
            .order_by("-as_of")
            .first()
        )
        if previous is not None:
            result.breakdown_flag = abs(result.avg_correlation - previous.avg_correlation) > settings.ARVIA["CORR_BREAKDOWN_DELTA"]
        snapshot, _ = CorrelationSnapshot.objects.update_or_create(
            as_of=result.as_of,
            window=result.window,
            method=result.method,
            universe_hash=result.universe_hash,
            defaults={
                "symbols": result.symbols,
                "matrix": {r: {c: round(float(v), 6) for c, v in row.items()} for r, row in result.matrix.iterrows()},
                "sector_matrix": result.sector_matrix,
                "avg_correlation": result.avg_correlation,
                "breakdown_flag": result.breakdown_flag,
                "shrinkage": result.shrinkage,
            },
        )
        snapshot.peers.all().delete()
        rows = []
        for symbol, peers in result.peers.items():
            for rank, (peer_symbol, value) in enumerate(peers, start=1):
                rows.append(
                    PeerCorrelation(
                        snapshot=snapshot,
                        company=by_symbol[symbol],
                        peer=by_symbol[peer_symbol],
                        correlation=value,
                        rank=rank,
                        same_sector=result.sectors.get(symbol) == result.sectors.get(peer_symbol),
                    )
                )
        PeerCorrelation.objects.bulk_create(rows)
        return snapshot

    def run(self, companies, as_of, persist=True, **kwargs):
        companies = list(companies)
        result = self.build(companies, as_of=as_of, **kwargs)
        snapshot = self.persist(result, companies) if persist else None
        return result, snapshot


def peer_signal(symbol, peers, direction_signals, min_correlation=0.2):
    weights, values, used = [], [], []
    for peer_symbol, correlation in peers.get(symbol, []):
        if correlation < min_correlation or peer_symbol not in direction_signals:
            continue
        weights.append(correlation)
        values.append(direction_signals[peer_symbol])
        used.append({"peer": peer_symbol, "correlation": round(correlation, 4), "signal": round(direction_signals[peer_symbol], 4)})
    if not weights:
        return 0.0, 0, []
    value = sum(w * v for w, v in zip(weights, values)) / sum(weights)
    return clamp(value), len(weights), used


def peer_signal_from_db(company, snapshot, horizon, as_of):
    from apps.forecasting.models import Forecast

    if snapshot is None:
        return 0.0, 0, []
    peer_rows = list(snapshot.peers.filter(company=company).select_related("peer").order_by("rank"))
    peers = {company.symbol: [(row.peer.symbol, row.correlation) for row in peer_rows]}
    signals = {}
    for row in peer_rows:
        forecast = (
            Forecast.objects.filter(company=row.peer, horizon=horizon, as_of__lte=as_of).order_by("-as_of").first()
        )
        if forecast is not None:
            signals[row.peer.symbol] = forecast.prob_up - forecast.prob_down
    return peer_signal(company.symbol, peers, signals)
