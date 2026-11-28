import numpy as np
from scipy.stats import norm, skew, kurtosis


def _expected_max_sr(n_trials, skew_sr=0.0, kurtosis_sr=3.0):
    euler_gamma = 0.5772156649015329

    if n_trials <= 1:
        return 0.0

    z1 = norm.ppf(1.0 - 1.0 / n_trials)
    z2 = norm.ppf(1.0 - 1.0 / (n_trials * np.e))

    e_max_sr = (1.0 - euler_gamma) * z1 + euler_gamma * z2

    return e_max_sr


def _sr_standard_error(returns, sr_hat, ann_factor=252):
    T = len(returns)
    if T < 5:
        return 1e6

    sr_daily = sr_hat / np.sqrt(ann_factor)
    s = skew(returns, nan_policy='omit')
    k = kurtosis(returns, nan_policy='omit', fisher=True)

    var_sr = (1.0 + 0.25 * sr_daily ** 2 * (k + 2)
              - sr_daily * s) / T

    return np.sqrt(max(var_sr, 1e-12)) * np.sqrt(ann_factor)


def deflated_sharpe_ratio(
    observed_sharpe,
    n_trials,
    strategy_returns,
    annualization_factor=252,
    risk_free_rate=0.071,
):
    returns = np.asarray(strategy_returns, dtype=np.float64)
    T = len(returns)

    if T < 5 or n_trials < 1:
        return {
            "dsr": 0.0,
            "p_value": 1.0,
            "expected_max_sr": 0.0,
            "sr_standard_error": 0.0,
            "interpretation": "Insufficient data or trials for DSR computation.",
        }

    e_max_sr = _expected_max_sr(max(n_trials, 1))

    se_sr = _sr_standard_error(returns, observed_sharpe, annualization_factor)

    if se_sr > 0:
        z = (observed_sharpe - e_max_sr) / se_sr
        dsr = norm.cdf(z)
    else:
        dsr = 1.0 if observed_sharpe > e_max_sr else 0.0

    p_value = 1.0 - dsr

    if dsr >= 0.95:
        interp = (f"DSR = {dsr:.4f} (p = {p_value:.4f}). "
                  f"SIGNIFICANT at 5% level. Observed Sharpe ({observed_sharpe:.3f}) "
                  f"exceeds E[max SR] ({e_max_sr:.3f}) after adjusting "
                  f"for {n_trials} trials.")
    elif dsr >= 0.90:
        interp = (f"DSR = {dsr:.4f} (p = {p_value:.4f}). "
                  f"MARGINALLY significant at 10% level. Exercise caution. "
                  f"n_trials = {n_trials}.")
    else:
        interp = (f"DSR = {dsr:.4f} (p = {p_value:.4f}). "
                  f"NOT significant. Observed Sharpe ({observed_sharpe:.3f}) "
                  f"may be inflated by testing {n_trials} configurations.")

    return {
        "dsr": dsr,
        "p_value": p_value,
        "expected_max_sr": e_max_sr,
        "sr_standard_error": se_sr,
        "interpretation": interp,
    }
