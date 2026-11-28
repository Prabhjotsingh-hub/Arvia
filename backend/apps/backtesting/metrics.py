import itertools
import math

import numpy as np
from scipy import stats

EULER_GAMMA = 0.5772156649015329


def sharpe(returns, periods_per_year=252.0, rf=0.0):
    r = np.asarray(returns, dtype=float)
    if len(r) < 2:
        return 0.0
    excess = r - rf / periods_per_year
    sd = excess.std(ddof=1)
    return float(excess.mean() / sd * math.sqrt(periods_per_year)) if sd > 0 else 0.0


def sortino(returns, periods_per_year=252.0):
    r = np.asarray(returns, dtype=float)
    downside = r[r < 0]
    if len(r) < 2 or len(downside) < 2:
        return 0.0
    dd = math.sqrt((downside ** 2).mean())
    return float(r.mean() / dd * math.sqrt(periods_per_year)) if dd > 0 else 0.0


def equity_from_returns(returns, start=1.0):
    return start * np.cumprod(1 + np.asarray(returns, dtype=float))


def max_drawdown(equity):
    e = np.asarray(equity, dtype=float)
    if len(e) == 0:
        return 0.0
    peak = np.maximum.accumulate(e)
    return float(((e - peak) / peak).min())


def cagr(equity, periods_per_year):
    e = np.asarray(equity, dtype=float)
    if len(e) < 2 or e[0] <= 0:
        return 0.0
    years = len(e) / periods_per_year
    return float((e[-1] / e[0]) ** (1 / years) - 1) if years > 0 and e[-1] > 0 else -1.0


def probabilistic_sharpe(sr, benchmark, n, skew, kurt):
    if n < 3:
        return 0.0
    denom = 1 - skew * sr + (kurt - 1) / 4 * sr ** 2
    if denom <= 0:
        return 0.0
    return float(stats.norm.cdf((sr - benchmark) * math.sqrt(n - 1) / math.sqrt(denom)))


def expected_max_sharpe(n_trials, sr_variance):
    if n_trials <= 1:
        return 0.0
    return math.sqrt(sr_variance) * (
        (1 - EULER_GAMMA) * stats.norm.ppf(1 - 1 / n_trials) + EULER_GAMMA * stats.norm.ppf(1 - 1 / (n_trials * math.e))
    )


def deflated_sharpe(returns, n_trials, sr_variance=None):
    r = np.asarray(returns, dtype=float)
    n = len(r)
    if n < 10 or r.std(ddof=1) == 0:
        return {"sr_per_period": 0.0, "psr": 0.0, "dsr": 0.0, "benchmark": 0.0, "n_trials": n_trials}
    sr = float(r.mean() / r.std(ddof=1))
    skew = float(stats.skew(r))
    kurt = float(stats.kurtosis(r, fisher=False))
    if sr_variance is None:
        sr_variance = max((1 - skew * sr + (kurt - 1) / 4 * sr ** 2) / (n - 1), 1e-12)
    benchmark = expected_max_sharpe(n_trials, sr_variance)
    return {
        "sr_per_period": sr,
        "psr": probabilistic_sharpe(sr, 0.0, n, skew, kurt),
        "dsr": probabilistic_sharpe(sr, benchmark, n, skew, kurt),
        "benchmark": benchmark,
        "skew": skew,
        "kurtosis": kurt,
        "n_trials": n_trials,
    }


def stationary_bootstrap_indices(n, mean_block, rng):
    p = 1.0 / max(mean_block, 1)
    idx = np.empty(n, dtype=int)
    idx[0] = rng.integers(n)
    jumps = rng.random(n) < p
    starts = rng.integers(n, size=n)
    for t in range(1, n):
        idx[t] = starts[t] if jumps[t] else (idx[t - 1] + 1) % n
    return idx


def bootstrap_sharpe(returns, periods_per_year, resamples=2000, mean_block=10, alpha=0.05, seed=7):
    r = np.asarray(returns, dtype=float)
    n = len(r)
    if n < 10:
        return {"low": 0.0, "high": 0.0, "mean": 0.0, "prob_positive": 0.0, "resamples": 0}
    rng = np.random.default_rng(seed)
    values = np.empty(resamples)
    for i in range(resamples):
        sample = r[stationary_bootstrap_indices(n, mean_block, rng)]
        values[i] = sharpe(sample, periods_per_year)
    return {
        "low": float(np.quantile(values, alpha / 2)),
        "high": float(np.quantile(values, 1 - alpha / 2)),
        "mean": float(values.mean()),
        "prob_positive": float((values > 0).mean()),
        "resamples": resamples,
    }


def cpcv_splits(n_samples, n_groups=6, n_test_groups=2, embargo_pct=0.01, purge=5):
    bounds = np.array_split(np.arange(n_samples), n_groups)
    embargo = int(math.ceil(n_samples * embargo_pct))
    for combo in itertools.combinations(range(n_groups), n_test_groups):
        test_idx = np.concatenate([bounds[g] for g in combo])
        train_mask = np.ones(n_samples, dtype=bool)
        for g in combo:
            start, end = bounds[g][0], bounds[g][-1]
            train_mask[max(0, start - purge) : min(n_samples, end + 1 + embargo)] = False
        yield np.where(train_mask)[0], test_idx, combo


def cpcv_distribution(returns, periods_per_year, n_groups=6, n_test_groups=2, embargo_pct=0.01, purge=5):
    r = np.asarray(returns, dtype=float)
    if len(r) < n_groups * 4:
        return {"n_paths": 0}
    sharpes = []
    for _, test_idx, _ in cpcv_splits(len(r), n_groups, n_test_groups, embargo_pct, purge):
        sharpes.append(sharpe(r[test_idx], periods_per_year))
    arr = np.array(sharpes)
    return {
        "n_paths": len(arr),
        "mean_sharpe": float(arr.mean()),
        "std_sharpe": float(arr.std(ddof=1)) if len(arr) > 1 else 0.0,
        "min_sharpe": float(arr.min()),
        "max_sharpe": float(arr.max()),
        "share_positive": float((arr > 0).mean()),
        "sharpes": [round(float(x), 4) for x in arr],
    }


def calibration_bins(confidences, hits, n_bins=5):
    c = np.asarray(confidences, dtype=float)
    h = np.asarray(hits, dtype=float)
    if len(c) == 0:
        return {"bins": [], "ece": 0.0, "brier": 0.0}
    edges = np.quantile(c, np.linspace(0, 1, n_bins + 1))
    edges = np.unique(edges)
    bins = []
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (c >= lo) & (c <= hi if hi == edges[-1] else c < hi)
        if mask.sum() == 0:
            continue
        raw = float(c[mask].mean())
        observed = float(h[mask].mean())
        bins.append({"raw": raw, "observed": observed, "n": int(mask.sum()), "low": float(lo), "high": float(hi)})
        ece += mask.mean() * abs(raw - observed)
    return {"bins": bins, "ece": float(ece), "brier": float(((c - h) ** 2).mean())}


def hrp_weights(cov):
    import pandas as pd
    from scipy.cluster.hierarchy import leaves_list, linkage
    from scipy.spatial.distance import squareform

    std = np.sqrt(np.diag(cov.values))
    corr = cov.values / np.outer(std, std)
    corr = np.clip(corr, -1, 1)
    distance = np.sqrt((1 - corr) / 2)
    np.fill_diagonal(distance, 0.0)
    order = leaves_list(linkage(squareform(distance, checks=False), method="single"))
    ordered = [cov.index[i] for i in order]

    def cluster_var(items):
        sub = cov.loc[items, items].values
        ivp = 1.0 / np.diag(sub)
        ivp /= ivp.sum()
        return float(ivp @ sub @ ivp)

    weights = pd.Series(1.0, index=ordered)
    clusters = [ordered]
    while clusters:
        clusters = [c[i:j] for c in clusters for i, j in ((0, len(c) // 2), (len(c) // 2, len(c))) if len(c) > 1]
        for k in range(0, len(clusters), 2):
            left, right = clusters[k], clusters[k + 1]
            v_left, v_right = cluster_var(left), cluster_var(right)
            alpha = 1 - v_left / (v_left + v_right)
            weights[left] *= alpha
            weights[right] *= 1 - alpha
    return weights / weights.sum()
