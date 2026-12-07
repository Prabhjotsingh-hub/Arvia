from __future__ import annotations

import copy
import logging
import math
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

from .dataset import (LOOKBACK, SPLITS, Scaler, SequenceStore, purged_masks,
                      ret_scale, save_json, targets_for)
from .features import HORIZONS, feature_columns

log = logging.getLogger("arvia.forecasting")

GBDT_MODELS = ["LightGBM", "XGBoost"]
DL_MODELS = ["LSTM", "GRU", "LSTM_GRU", "BiLSTM_Attention", "CNN_BiLSTM_Attention",
             "Transformer_TCN", "TFT"]
ALL_MODELS = DL_MODELS + GBDT_MODELS
ENSEMBLE_MEMBERS = GBDT_MODELS
HEADS = ("trend", "price", "vol", "price_pred")
HIGH_CONF_COVERAGE = 0.25


def _lgb_params(head):
    base = dict(learning_rate=0.02, num_leaves=15, min_child_samples=2000, subsample=0.7,
                subsample_freq=1, colsample_bytree=0.5, reg_lambda=10.0, verbose=-1, n_jobs=2)
    if head == "trend":
        return dict(base, objective="binary")
    if head == "price":
        return dict(base, objective="huber", alpha=1.0)
    return dict(base, objective="regression", learning_rate=0.03, num_leaves=31, min_child_samples=1000)


def _xgb_params(head):
    base = dict(learning_rate=0.03, max_depth=4, min_child_weight=500 if head == "trend" else 200,
                subsample=0.7, colsample_bytree=0.5, reg_lambda=10.0, tree_method="hist", n_jobs=2)
    if head == "trend":
        return dict(base, objective="binary:logistic", eval_metric="logloss")
    if head == "price":
        return dict(base, objective="reg:pseudohubererror", huber_slope=1.0)
    return dict(base, objective="reg:squarederror")


def _fit_gbdt(kind, head, Xtr, ytr, Xva=None, yva=None, n_estimators=None):
    max_rounds = 800
    if kind == "LightGBM":
        import lightgbm as lgb

        params = _lgb_params(head)
        cls = lgb.LGBMClassifier if head == "trend" else lgb.LGBMRegressor
        if n_estimators is None:
            m = cls(n_estimators=max_rounds, **params)
            m.fit(Xtr, ytr, eval_set=[(Xva, yva)],
                  callbacks=[lgb.early_stopping(80, verbose=False)])
            best = int(np.clip(m.best_iteration_ or max_rounds, 60, max_rounds))
            m = cls(n_estimators=best, **params).fit(Xtr, ytr)
            return m, best
        return cls(n_estimators=n_estimators, **params).fit(Xtr, ytr), n_estimators
    else:
        import xgboost as xgb

        params = _xgb_params(head)
        cls = xgb.XGBClassifier if head == "trend" else xgb.XGBRegressor
        if n_estimators is None:
            m = cls(n_estimators=max_rounds, early_stopping_rounds=80, **params)
            m.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
            best = int(np.clip((m.best_iteration or max_rounds) + 1, 60, max_rounds))
            m = cls(n_estimators=best, **params).fit(Xtr, ytr, verbose=False)
            return m, best
        return cls(n_estimators=n_estimators, **params).fit(Xtr, ytr, verbose=False), n_estimators


def gbdt_predict(models: dict, X: pd.DataFrame) -> dict:
    out = {}
    for head, m in models.items():
        out[head] = m.predict_proba(X)[:, 1] if head == "trend" else m.predict(X)
    return out


def train_gbdt(kind, panel, fc, masks_by_h, refit=True):
    eval_models, deploy, rounds, eval_preds = {}, {}, {}, {}
    for h in HORIZONS:
        tr, es, va, te = masks_by_h[h]
        y = targets_for(panel, h)
        eval_models[h], rounds[h], deploy[h], eval_preds[h] = {}, {}, {}, {}
        for head in HEADS:
            ok = ~np.isnan(y[head])
            t0 = time.time()
            m, n = _fit_gbdt(kind, head, panel.loc[tr & ok, fc], y[head][tr & ok],
                             panel.loc[es & ok, fc], y[head][es & ok])
            eval_models[h][head], rounds[h][head] = m, n
            log.info("%s h=%d %-10s rounds=%d (%.0fs)", kind, h, head, n, time.time() - t0)
        eval_preds[h] = {"val": gbdt_predict(eval_models[h], panel.loc[va, fc]),
                         "test": gbdt_predict(eval_models[h], panel.loc[te, fc])}
        for head in HEADS:
            if refit:
                ok = ~np.isnan(y[head])
                m, _ = _fit_gbdt(kind, head, panel.loc[ok, fc], y[head][ok],
                                 n_estimators=int(rounds[h][head] * 1.1))
                deploy[h][head] = m
            else:
                deploy[h][head] = eval_models[h][head]
    return deploy, eval_preds, rounds


LOSS_W = {"trend": 1.0, "price": 0.5, "vol": 0.5, "price_pred": 0.25}


def _stack_targets(frame: pd.DataFrame) -> np.ndarray:
    out = np.full((len(frame), len(HEADS), len(HORIZONS)), np.nan, dtype=np.float32)
    for j, h in enumerate(HORIZONS):
        t = targets_for(frame, h)
        for i, head in enumerate(HEADS):
            out[:, i, j] = t[head]
    return out


def _masked_loss(out, yb):
    import torch
    import torch.nn.functional as F

    total = 0.0
    for i, head in enumerate(HEADS):
        y = yb[:, i, :]
        m = ~torch.isnan(y)
        if m.sum() == 0:
            continue
        p = out[head][m]
        t = torch.nan_to_num(y)[m]
        if head == "trend":
            l = F.binary_cross_entropy_with_logits(p, t)
        elif head == "price":
            l = F.huber_loss(p, t, delta=1.0)
        else:
            l = F.mse_loss(p, t)
        total = total + LOSS_W[head] * l
    return total


def _predict_dl(model, store, ends, bs=4096):
    import torch

    model.eval()
    res = {h: [] for h in HEADS}
    with torch.no_grad():
        for i in range(0, len(ends), bs):
            xb = torch.from_numpy(store.batch(ends[i:i + bs]))
            o = model(xb)
            for h in HEADS:
                v = o[h]
                res[h].append((torch.sigmoid(v) if h == "trend" else v).numpy())
    return {h: np.concatenate(v) if v else np.zeros((0, len(HORIZONS))) for h, v in res.items()}


def train_dl(name, store: SequenceStore, Y: np.ndarray, seg: dict, hidden=32, epochs=10,
             patience=3, batch=512, lr=5e-4, train_stride=2, fixed_epochs=None, seed=42, log_every=True):
    import torch

    from .architectures import DL_MODEL_MAP

    torch.manual_seed(seed)
    np.random.seed(seed)
    model = DL_MODEL_MAP[name](input_dim=store.X.shape[1], hidden_dim=hidden)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=1)
    tr_ends = seg["train"][::train_stride]
    va_ends = seg.get("val")
    best, best_state, best_ep, bad = math.inf, None, 0, 0
    n_ep = fixed_epochs or epochs
    for ep in range(1, n_ep + 1):
        model.train()
        perm = np.random.permutation(tr_ends)
        t0, tot, nb = time.time(), 0.0, 0
        for i in range(0, len(perm), batch):
            e = perm[i:i + batch]
            xb = torch.from_numpy(store.batch(e))
            xb = xb + 0.05 * torch.randn_like(xb)
            yb = torch.from_numpy(Y[e])
            loss = _masked_loss(model(xb), yb)
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            tot += float(loss)
            nb += 1
        msg = f"{name} ep{ep} train={tot / max(nb, 1):.4f}"
        if fixed_epochs is None and va_ends is not None:
            pv = _predict_dl(model, store, va_ends)
            aucs, vcs = [], []
            for j in range(Y.shape[2]):
                yt_, pt_ = Y[va_ends, 0, j], pv["trend"][:, j]
                ok = ~np.isnan(yt_)
                if ok.sum() > 100 and len(np.unique(yt_[ok])) > 1:
                    aucs.append(roc_auc_score(yt_[ok], pt_[ok]))
                yv_, pv_ = Y[va_ends, 2, j], pv["vol"][:, j]
                ok = ~np.isnan(yv_)
                if ok.sum() > 100:
                    vcs.append(np.corrcoef(yv_[ok], pv_[ok])[0, 1])
            score = float(np.mean(aucs)) + 0.1 * float(np.nanmean(vcs) if vcs else 0)
            vl = -score
            sched.step(vl)
            msg += f" val_auc={np.mean(aucs):.4f} vol_corr={np.nanmean(vcs):.3f}"
            if vl < best - 1e-4:
                best, best_state, best_ep, bad = vl, copy.deepcopy(model.state_dict()), ep, 0
            else:
                bad += 1
            if bad >= patience:
                log.info(msg + f" ({time.time() - t0:.0f}s) early stop")
                break
        if log_every:
            log.info(msg + f" ({time.time() - t0:.0f}s)")
    if best_state is not None:
        model.load_state_dict(best_state)
    else:
        best_ep = n_ep
    return model, best_ep


def fit_recalibration(vals_v, yv):
    out = {}
    for head in ("price", "price_pred"):
        p, y = vals_v[head], yv[head]
        ok = ~np.isnan(p) & ~np.isnan(y)
        k = float(np.dot(p[ok], y[ok]) / (np.dot(p[ok], p[ok]) + 1e-9))
        out[f"{head}_k"] = float(np.clip(k, 0.0, 1.0))
    p, y = vals_v["vol"], yv["vol"]
    ok = ~np.isnan(p) & ~np.isnan(y)
    b, a = np.polyfit(p[ok], y[ok], 1)
    out["vol_b"], out["vol_a"] = float(np.clip(b, 0.0, 1.5)), float(a)
    return out


def apply_recalibration(rc, vals):
    if not rc:
        return vals
    v = dict(vals)
    v["price"] = vals["price"] * rc["price_k"]
    v["price_pred"] = vals["price_pred"] * rc["price_pred_k"]
    v["vol"] = rc["vol_a"] + rc["vol_b"] * vals["vol"]
    return v


def fit_calibrator(p, y):
    ok = ~np.isnan(y) & ~np.isnan(p)
    iso = IsotonicRegression(out_of_bounds="clip", y_min=0.02, y_max=0.98)
    iso.fit(p[ok], y[ok])
    return {"x": iso.X_thresholds_.tolist(), "y": iso.y_thresholds_.tolist()}


def apply_calibrator(cal, p):
    if not cal:
        return p
    return np.interp(p, cal["x"], cal["y"])


def direction_metrics(p, y, thr=None):
    ok = ~np.isnan(y) & ~np.isnan(p)
    p, y = p[ok], y[ok]
    pred = (p > 0.5).astype(float)
    conf = np.abs(p - 0.5)
    out = {
        "n": int(len(y)),
        "accuracy": float((pred == y).mean()),
        "up_rate": float(y.mean()),
        "baseline_accuracy": float(max(y.mean(), 1 - y.mean())),
        "auc": float(roc_auc_score(y, p)) if len(np.unique(y)) > 1 else 0.5,
        "brier": float(brier_score_loss(y, np.clip(p, 0, 1))),
    }
    tpr = ((pred == 1) & (y == 1)).sum() / max((y == 1).sum(), 1)
    tnr = ((pred == 0) & (y == 0)).sum() / max((y == 0).sum(), 1)
    out["balanced_accuracy"] = float((tpr + tnr) / 2)
    if thr is not None:
        hi = conf >= thr
        out["high_conf_threshold"] = float(thr)
        out["high_conf_coverage"] = float(hi.mean())
        out["high_conf_accuracy"] = float((pred[hi] == y[hi]).mean()) if hi.any() else None
        out["high_conf_n"] = int(hi.sum())
    order = np.argsort(-conf)
    curve = []
    for cov in (0.1, 0.2, 0.3, 0.5, 0.75, 1.0):
        k = max(int(len(order) * cov), 1)
        sel = order[:k]
        curve.append({"coverage": cov, "accuracy": float((pred[sel] == y[sel]).mean())})
    out["coverage_curve"] = curve
    bins = np.linspace(0, 1, 11)
    rel = []
    idx = np.clip(np.digitize(p, bins) - 1, 0, 9)
    for b in range(10):
        m = idx == b
        if m.sum() >= 50:
            rel.append({"p": float(p[m].mean()), "freq": float(y[m].mean()), "n": int(m.sum())})
    out["reliability"] = rel
    return out


def bootstrap_ci(p, y, n=500, seed=0):
    ok = ~np.isnan(y) & ~np.isnan(p)
    p, y = p[ok], y[ok]
    rng = np.random.default_rng(seed)
    acc = (p > 0.5) == y
    blocks = np.array_split(np.arange(len(acc)), 200)
    vals = []
    for _ in range(n):
        pick = rng.integers(0, len(blocks), len(blocks))
        vals.append(np.concatenate([acc[blocks[i]] for i in pick]).mean())
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def regression_metrics(pred_ret, true_ret, pred_vol, true_vol, naive_vol, dates):
    out = {}
    ok = ~np.isnan(true_ret) & ~np.isnan(pred_ret)
    ic = spearmanr(pred_ret[ok], true_ret[ok])[0] if np.std(pred_ret[ok]) > 0 else 0.0
    out["return_ic_pooled"] = float(0.0 if np.isnan(ic) else ic)
    df = pd.DataFrame({"d": dates[ok], "p": pred_ret[ok], "y": true_ret[ok]})
    df["rp"] = df.groupby("d")["p"].rank()
    df["ry"] = df.groupby("d")["y"].rank()
    ics = []
    for _, g in df.groupby("d"):
        if len(g) > 10 and g.rp.std() > 0:
            ics.append(np.corrcoef(g.rp, g.ry)[0, 1])
    out["return_ic_daily_mean"] = float(np.mean(ics)) if ics else 0.0
    out["return_sign_accuracy"] = float(((pred_ret[ok] > 0) == (true_ret[ok] > 0)).mean())
    okv = ~np.isnan(true_vol) & ~np.isnan(pred_vol) & ~np.isnan(naive_vol)
    ly, lp, ln = np.log(true_vol[okv] + 1e-4), np.log(pred_vol[okv] + 1e-4), np.log(naive_vol[okv] + 1e-4)
    ss = ((ly - ly.mean()) ** 2).sum()
    out["vol_corr"] = float(np.corrcoef(lp, ly)[0, 1])
    out["vol_r2_log"] = float(1 - ((ly - lp) ** 2).sum() / ss)
    out["vol_r2_naive"] = float(1 - ((ly - ln) ** 2).sum() / ss)
    out["vol_mape"] = float(np.mean(np.abs(pred_vol[okv] - true_vol[okv]) / true_vol[okv]))
    out["vol_mape_naive"] = float(np.mean(np.abs(naive_vol[okv] - true_vol[okv]) / true_vol[okv]))
    return out


def price_metrics(pred_logret, true_logret):
    ok = ~np.isnan(true_logret) & ~np.isnan(pred_logret)
    pp, tp = np.exp(pred_logret[ok]), np.exp(true_logret[ok])
    mape = float(np.mean(np.abs(pp - tp) / tp))
    naive = float(np.mean(np.abs(1 - tp) / tp))
    return {"price_mape": mape, "price_mape_naive": naive, "price_accuracy": 1 - mape}


def backtest(dates, tickers, prob, fwd_ret, h, top_k=10, cost_bps=10):
    df = pd.DataFrame({"d": dates, "t": tickers, "p": prob, "r": fwd_ret}).dropna()
    ud = np.sort(df.d.unique())[::h]
    rows = []
    for d in ud:
        g = df[df.d == d]
        if len(g) < top_k * 2:
            continue
        top = g.nlargest(top_k, "p")
        strat = np.expm1(top.r).mean() - 2 * cost_bps / 1e4
        bench = np.expm1(g.r).mean()
        rows.append((pd.Timestamp(d), strat, bench))
    if not rows:
        return {}
    bt = pd.DataFrame(rows, columns=["date", "strategy", "benchmark"]).set_index("date")
    per_year = 252 / h
    res = {}
    for col in ("strategy", "benchmark"):
        r = bt[col]
        eq = (1 + r).cumprod()
        years = len(r) / per_year
        res[col] = {
            "cagr": float(eq.iloc[-1] ** (1 / max(years, 1e-9)) - 1),
            "sharpe": float(r.mean() / (r.std() + 1e-12) * np.sqrt(per_year)),
            "max_drawdown": float((eq / eq.cummax() - 1).min()),
            "hit_rate": float((r > 0).mean()),
        }
    res["excess_hit_rate"] = float((bt.strategy > bt.benchmark).mean())
    res["periods"] = int(len(bt))
    res["equity"] = [{"date": d.strftime("%Y-%m-%d"), "strategy": float(s), "benchmark": float(b)}
                     for d, s, b in zip(bt.index, (1 + bt.strategy).cumprod(), (1 + bt.benchmark).cumprod())]
    try:
        from .validation.dsr import deflated_sharpe_ratio

        sr = res["strategy"]["sharpe"]
        d = deflated_sharpe_ratio(sr, n_trials=2 * len(ALL_MODELS) * len(HORIZONS) + 2,
                                  strategy_returns=bt.strategy.values, annualization_factor=per_year,
                                  risk_free_rate=0.0)
        res["deflated_sharpe"] = float(d["dsr"])
    except Exception as exc:  # pragma: no cover
        log.warning("DSR failed: %s", exc)
    return res


def run_training(panel: pd.DataFrame, out_dir: Path, models=None, refit=True, dl_epochs=10,
                 dl_hidden=32, dl_stride=2, progress=print):
    import torch

    torch.set_num_threads(max(1, torch.get_num_threads()))
    out_dir.mkdir(parents=True, exist_ok=True)
    models = models or ALL_MODELS
    fc = feature_columns(panel)
    panel = panel[panel.index >= pd.Timestamp(SPLITS["train_start"])].copy()
    panel = panel.reset_index().sort_values(["Ticker", "Date"]).set_index("Date")
    masks = {h: purged_masks(panel.index, h) for h in HORIZONS}
    tr5 = masks[5][0]
    scaler = Scaler.fit(panel[tr5], fc)

    eval_preds = {}
    meta_models = {}

    for kind in [m for m in models if m in GBDT_MODELS]:
        progress(f"Training {kind} (3 horizons × 4 heads)…")
        deploy, preds, rounds = train_gbdt(kind, panel, fc, masks, refit=refit)
        joblib.dump(deploy, out_dir / f"{kind}.pkl", compress=3)
        eval_preds[kind] = preds
        meta_models[kind] = {"type": "tree", "rounds": rounds}

    dl = [m for m in models if m in DL_MODELS]
    if dl:
        store = SequenceStore(panel, scaler)
        frame = store.frame
        Y = _stack_targets(frame)
        tr5_, es5_, _, _ = purged_masks(frame.index, 5)
        valid = store.valid_end
        has_any = ~np.all(np.isnan(Y[:, 0, :]), axis=1)
        seg = {"train": np.flatnonzero(tr5_ & valid & has_any), "val": np.flatnonzero(es5_ & valid & has_any)}
        order_masks = {h: purged_masks(frame.index, h) for h in HORIZONS}
        for name in dl:
            progress(f"Training {name} (multi-horizon, 4 heads)…")
            t0 = time.time()
            model, best_ep = train_dl(name, store, Y, seg, hidden=dl_hidden, epochs=dl_epochs, train_stride=dl_stride)
            preds = {}
            for j, h in enumerate(HORIZONS):
                _, _, va_h, te_h = order_masks[h]
                pv = _predict_dl(model, store, np.flatnonzero(va_h & valid))
                pt = _predict_dl(model, store, np.flatnonzero(te_h & valid))
                preds[h] = {"val": {k: v[:, j] for k, v in pv.items()},
                            "test": {k: v[:, j] for k, v in pt.items()},
                            "_val_idx": np.flatnonzero(va_h & valid),
                            "_test_idx": np.flatnonzero(te_h & valid)}
            if refit:
                progress(f"Refitting {name} on all labelled data ({best_ep} epochs)…")
                all_ends = np.flatnonzero(valid & has_any)
                model, _ = train_dl(name, store, Y, {"train": all_ends}, hidden=dl_hidden,
                                    fixed_epochs=best_ep, train_stride=dl_stride, log_every=False)
            torch.save({"state_dict": model.state_dict(), "input_dim": store.X.shape[1],
                        "hidden_dim": dl_hidden, "best_epoch": best_ep}, out_dir / f"{name}.pth")
            eval_preds[name] = preds
            meta_models[name] = {"type": "dl", "best_epoch": best_ep, "hidden_dim": dl_hidden,
                                 "train_seconds": round(time.time() - t0)}
        dl_frame = frame
    else:
        dl_frame = None

    progress("Evaluating on the untouched 2024+ hold-out…")
    metrics, calibrators, thresholds, weights, recal = {}, {}, {}, {}, {}
    holdout = []
    key_panel = panel.reset_index()[["Date", "Ticker"]]
    for h in HORIZONS:
        _, _, va, te = masks[h]
        yv, yt = targets_for(panel[va], h), targets_for(panel[te], h)
        te_frame = panel[te]
        per_model_val_p, per_model_test = {}, {}
        for name, preds in eval_preds.items():
            P = preds[h]
            if name in DL_MODELS:
                fk = dl_frame.reset_index()[["Date", "Ticker"]]
                def realign(idx, vals, mask):
                    s = pd.DataFrame({"Date": fk.Date.values[idx], "Ticker": fk.Ticker.values[idx]})
                    for k, v in vals.items():
                        s[k] = v
                    tgt = key_panel[mask].merge(s, on=["Date", "Ticker"], how="left")
                    return {k: tgt[k].to_numpy() for k in vals}
                vals_v = realign(P["_val_idx"], P["val"], va)
                vals_t = realign(P["_test_idx"], P["test"], te)
            else:
                vals_v, vals_t = P["val"], P["test"]
            rc = fit_recalibration(vals_v, yv)
            recal.setdefault(name, {})[str(h)] = rc
            vals_v, vals_t = apply_recalibration(rc, vals_v), apply_recalibration(rc, vals_t)
            cal = fit_calibrator(vals_v["trend"], yv["trend"])
            pv_cal = apply_calibrator(cal, vals_v["trend"])
            thr = float(np.nanquantile(np.abs(pv_cal - 0.5), 1 - HIGH_CONF_COVERAGE))
            calibrators.setdefault(name, {})[str(h)] = cal
            thresholds.setdefault(name, {})[str(h)] = thr
            okv = ~np.isnan(yv["trend"]) & ~np.isnan(vals_v["trend"])
            val_auc = roc_auc_score(yv["trend"][okv], vals_v["trend"][okv])
            if name in ENSEMBLE_MEMBERS:
                weights.setdefault(str(h), {})[name] = float(max(val_auc - 0.5, 0.0))
            pt_cal = apply_calibrator(cal, vals_t["trend"])
            per_model_val_p[name] = pv_cal
            per_model_test[name] = {**vals_t, "trend_cal": pt_cal}

            s = ret_scale(h)
            pred_ret = vals_t["price"] * s
            pred_vol = np.exp(vals_t["vol"]) * (te_frame["Vol_60"].to_numpy() + 1e-4)
            m = direction_metrics(pt_cal, yt["trend"], thr)
            m["accuracy_ci95"] = bootstrap_ci(pt_cal, yt["trend"])
            m["val_auc"] = float(val_auc)
            m.update(regression_metrics(pred_ret, te_frame[f"Target_Ret_{h}d"].to_numpy(), pred_vol,
                                        te_frame[f"Target_Vol_{h}d"].to_numpy(),
                                        te_frame["Vol_60"].to_numpy(), te_frame.index.to_numpy()))
            m.update(price_metrics(vals_t["price_pred"] * s, te_frame[f"Target_Ret_{h}d"].to_numpy()))
            metrics.setdefault(name, {})[str(h)] = m

        raw = weights.get(str(h)) or {n: 1.0 for n in per_model_val_p}
        n = len(raw)
        tot = sum(raw.values())
        w = {k: 0.5 / n + (0.5 * v / tot if tot > 0 else 0.5 / n) for k, v in raw.items()}
        weights[str(h)] = w
        ens_v = sum(w[n] * np.nan_to_num(per_model_val_p[n], nan=0.5) for n in w)
        cal = fit_calibrator(ens_v, yv["trend"])
        ens_v_cal = apply_calibrator(cal, ens_v)
        thr = float(np.nanquantile(np.abs(ens_v_cal - 0.5), 1 - HIGH_CONF_COVERAGE))
        calibrators.setdefault("Ensemble", {})[str(h)] = cal
        thresholds.setdefault("Ensemble", {})[str(h)] = thr
        ens_t = apply_calibrator(cal, sum(w[n] * np.nan_to_num(per_model_test[n]["trend_cal"], nan=0.5) for n in w))
        s = ret_scale(h)
        e_ret = sum(w[n] * np.nan_to_num(per_model_test[n]["price"]) for n in w) * s
        e_vol = np.exp(sum(w[n] * np.nan_to_num(per_model_test[n]["vol"]) for n in w)) * (te_frame["Vol_60"].to_numpy() + 1e-4)
        e_pp = sum(w[n] * np.nan_to_num(per_model_test[n]["price_pred"]) for n in w) * s
        m = direction_metrics(ens_t, yt["trend"], thr)
        m["accuracy_ci95"] = bootstrap_ci(ens_t, yt["trend"])
        m.update(regression_metrics(e_ret, te_frame[f"Target_Ret_{h}d"].to_numpy(), e_vol,
                                    te_frame[f"Target_Vol_{h}d"].to_numpy(), te_frame["Vol_60"].to_numpy(),
                                    te_frame.index.to_numpy()))
        m.update(price_metrics(e_pp, te_frame[f"Target_Ret_{h}d"].to_numpy()))
        m["backtest"] = backtest(te_frame.index.to_numpy(), te_frame["Ticker"].to_numpy(), ens_t,
                                 te_frame[f"Target_Ret_{h}d"].to_numpy(), h)
        reg = te_frame["Regime"].to_numpy()
        yy = yt["trend"]
        m["accuracy_by_regime"] = {
            lbl: float(((ens_t[(reg == r) & ~np.isnan(yy)] > 0.5) == yy[(reg == r) & ~np.isnan(yy)]).mean())
            for r, lbl in ((0, "Low-Vol Bull"), (1, "Normal"), (2, "High-Vol Bear"))
            if ((reg == r) & ~np.isnan(yy)).sum() > 100
        }
        metrics.setdefault("Ensemble", {})[str(h)] = m
        holdout.append(pd.DataFrame({"date": te_frame.index, "ticker": te_frame["Ticker"].to_numpy(), "horizon": h,
                                     "p_up": ens_t, "high_conf": np.abs(ens_t - 0.5) >= thr, "up": yt["trend"]}))
        progress(f"h={h}d ensemble acc={m['accuracy']:.3f} (high-conf {m.get('high_conf_accuracy') or 0:.3f}"
                 f" @ {m.get('high_conf_coverage', 0):.0%} coverage) AUC={m['auc']:.3f} vol corr={m['vol_corr']:.3f}")

    importance = {}
    if (out_dir / "LightGBM.pkl").exists():
        lg = joblib.load(out_dir / "LightGBM.pkl")
        for head in ("trend", "vol"):
            imp = lg[20][head].booster_.feature_importance("gain")
            s = pd.Series(imp, index=fc).sort_values(ascending=False)
            importance[head] = [{"feature": k, "gain": float(v / s.sum())} for k, v in s.head(15).items()]

    labelled_end = panel.dropna(subset=["Target_Ret_5d"]).index.max()
    meta = {
        "version": 2,
        "trained_at": pd.Timestamp.now().isoformat(timespec="seconds"),
        "data_end": str(panel.index.max().date()),
        "labelled_end": str(labelled_end.date()),
        "splits": SPLITS,
        "refit_on_all_data": refit,
        "horizons": list(HORIZONS),
        "lookback": LOOKBACK,
        "feature_cols": fc,
        "scaler": scaler.to_json(),
        "models": meta_models,
        "calibrators": calibrators,
        "recalibration": recal,
        "thresholds": thresholds,
        "ensemble_weights": weights,
        "ensemble_members": [m for m in ENSEMBLE_MEMBERS if m in eval_preds],
        "importance": importance,
        "n_tickers": int(panel["Ticker"].nunique()),
        "n_rows": int(len(panel)),
    }
    pd.concat(holdout).dropna(subset=["up"]).to_parquet(out_dir / "holdout_predictions.parquet")
    save_json(out_dir / "meta.json", meta)
    save_json(out_dir / "metrics.json", metrics)
    progress("Done.")
    return meta, metrics
