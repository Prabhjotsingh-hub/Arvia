from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, leaves_list, linkage
from scipy.spatial.distance import squareform

from market import providers
from market.universe import PILOT_UNIVERSE, company_name, sector_of


def _returns(symbols, window, drop=True):
    closes = {}
    for s in symbols:
        try:
            closes[s] = providers.get_history(s)["Close"]
        except providers.DataUnavailable:
            continue
    px = pd.DataFrame(closes).sort_index().ffill()
    rets = np.log(px / px.shift(1)).iloc[-(window + 1):].dropna(how="all")
    return rets.dropna(axis=1, thresh=int(window * 0.8)) if drop else rets


def _hrp(cov: pd.DataFrame, order: list[str]) -> dict:
    w = pd.Series(1.0, index=order)
    clusters = [order]
    while clusters:
        clusters = [c[j:k] for c in clusters for j, k in ((0, len(c) // 2), (len(c) // 2, len(c))) if len(c) > 1]
        for i in range(0, len(clusters), 2):
            a, b = clusters[i], clusters[i + 1]
            def cvar(items):
                c = cov.loc[items, items].values
                ivp = 1 / np.diag(c)
                ivp /= ivp.sum()
                return float(ivp @ c @ ivp)
            va, vb = cvar(a), cvar(b)
            alpha = 1 - va / (va + vb)
            w[a] *= alpha
            w[b] *= 1 - alpha
    return {k: round(float(v), 4) for k, v in (w / w.sum()).items()}


def correlation_map(symbols=None, window: int = 120, include_indices=True) -> dict:
    symbols = list(dict.fromkeys(symbols or PILOT_UNIVERSE))
    rets = _returns(symbols, window)
    syms = list(rets.columns)
    if len(syms) < 2:
        return {"symbols": syms, "matrix": [], "order": syms}
    corr = rets.corr()
    dist = np.sqrt(np.clip((1 - corr.values) / 2, 0, 1))
    np.fill_diagonal(dist, 0)
    link = linkage(squareform(dist, checks=False), method="single")
    order = [syms[i] for i in leaves_list(link)]
    k = max(2, min(4, len(syms) // 2))
    cl = fcluster(link, k, criterion="maxclust")
    clusters = {s: int(c) for s, c in zip(syms, cl)}

    nifty = np.log(providers.get_history("NIFTY50")["Close"]).diff()
    rv_pct = nifty.rolling(20).std().rolling(252, min_periods=126).rank(pct=True)
    long = _returns(syms, 1000, drop=False).reindex(columns=syms)
    stress_days = (rv_pct.reindex(long.index) > 0.8).fillna(False)
    calm_days = (rv_pct.reindex(long.index) < 0.2).fillna(False)
    stress = long[stress_days].corr(min_periods=15).fillna(0) if stress_days.sum() > 20 else None
    calm = long[calm_days].corr(min_periods=30).fillna(0)

    iu = np.triu_indices(len(syms), 1)
    avg_corr = float(corr.values[iu].mean())
    avg_stress = float(stress.loc[syms, syms].values[iu].mean()) if stress is not None else None
    avg_calm = float(calm.loc[syms, syms].values[iu].mean())

    cov = rets.cov() * 252
    hrp = _hrp(cov, order)
    vol = (rets.std() * np.sqrt(252)).round(4).to_dict()
    ivp = (1 / rets.var())
    ivp = (ivp / ivp.sum()).round(4).to_dict()

    sectors = {}
    if include_indices:
        idx = _returns(["NIFTY50", "NIFTYBANK", "NIFTYIT", "NIFTYENERGY", "NIFTYFMCG", "NIFTYPHARMA", "NIFTYAUTO"], window)
        sc = idx.corr()
        sectors = {"labels": list(sc.columns), "matrix": sc.round(3).values.tolist()}

    return {
        "window": window,
        "asOf": rets.index.max().strftime("%Y-%m-%d"),
        "symbols": order,
        "names": {s: company_name(s) for s in order},
        "sectors_of": {s: sector_of(s) for s in order},
        "matrix": corr.loc[order, order].round(3).values.tolist(),
        "stress_matrix": stress.loc[order, order].round(3).values.tolist() if stress is not None else None,
        "clusters": clusters,
        "avg_corr": round(avg_corr, 3),
        "avg_corr_stress": round(avg_stress, 3) if avg_stress is not None else None,
        "avg_corr_calm": round(avg_calm, 3),
        "stress_days": int(stress_days.sum()),
        "calm_days": int(calm_days.sum()),
        "hrp_weights": hrp,
        "inverse_vol_weights": ivp,
        "annual_vol": vol,
        "sector_indices": sectors,
    }


def peers(symbol: str, universe=None, window: int = 120) -> dict:
    universe = list(dict.fromkeys((universe or PILOT_UNIVERSE) + [symbol]))
    rets = _returns(universe + ["NIFTY50"], window)
    if symbol not in rets:
        return {}
    c = rets.corr()[symbol].drop([symbol, "NIFTY50"], errors="ignore").dropna().sort_values()
    m = rets["NIFTY50"]
    beta = float(rets[symbol].cov(m) / m.var())
    long = _returns([symbol, "NIFTY50"], 750, drop=False).dropna()
    down = long["NIFTY50"] < -0.01
    down_capture = float(long.loc[down, symbol].mean() / long.loc[down, "NIFTY50"].mean()) if down.sum() > 20 else None
    return {
        "beta": round(beta, 2),
        "corr_market": round(float(rets[symbol].corr(m)), 2),
        "most_correlated": [{"symbol": s, "corr": round(float(v), 2)} for s, v in c.iloc[::-1].head(3).items()],
        "least_correlated": [{"symbol": s, "corr": round(float(v), 2)} for s, v in c.head(3).items()],
        "downside_capture": round(down_capture, 2) if down_capture is not None else None,
    }
