import datetime as dt
import logging

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from core.api import api_login_required, err, ok, param
from market import providers
from market.universe import normalise_symbol

from .ml.inference import ArtifactsMissing, get_forecaster
from .ml.training import ALL_MODELS
from .models import PredictionLog

log = logging.getLogger("arvia.forecasting")


def _log_predictions(sym, res, horizons):
    meta = res.get("_meta", {})
    for h in horizons:
        e = res.get(h, {}).get("Ensemble")
        if not e:
            continue
        try:
            PredictionLog.objects.get_or_create(
                symbol=sym, horizon=h, as_of=dt.date.fromisoformat(meta["asOf"]), model="Ensemble",
                defaults={"prob_up": e["probUp"], "expected_return": e["priceReturn"], "base_close": meta["close"]})
        except Exception as exc:
            log.warning("prediction log failed: %s", exc)


@api_login_required
def status(request):
    fc = get_forecaster()
    meta = fc.meta or {}
    return ok({
        "status": "online" if fc.ready else "untrained",
        "modelsLoaded": len(fc.loaded_models()),
        "models": [{"name": m, "type": meta.get("models", {}).get(m, {}).get("type"),
                    "horizons": meta.get("horizons", [])} for m in fc.loaded_models()],
        "allModelNames": ALL_MODELS,
        "trainedAt": meta.get("trained_at"), "dataEnd": meta.get("data_end"),
        "labelledEnd": meta.get("labelled_end"), "splits": meta.get("splits"),
        "nTickers": meta.get("n_tickers"), "device": "cpu",
    })


@api_login_required
@require_http_methods(["GET", "POST"])
def predict(request):
    sym = normalise_symbol(param(request, "symbol", ""))
    model = param(request, "model", "Ensemble")
    try:
        h = int(param(request, "horizon", 5))
    except (TypeError, ValueError):
        return err("horizon must be 5, 20 or 60")
    if h not in (5, 20, 60):
        return err("horizon must be 5, 20 or 60")
    try:
        res = get_forecaster().predict_many([sym], horizons=(h,))
    except ArtifactsMissing as e:
        return err(str(e), 503)
    except providers.DataUnavailable as e:
        return err(str(e), 404)
    if sym not in res:
        return err(f"insufficient history for {sym}", 404)
    _log_predictions(sym, res[sym], (h,))
    p = res[sym][h].get(model)
    if p is None:
        return err(f"model {model} not loaded", 404)
    return ok({**p, "model": model, "horizon": h, "symbol": sym, **res[sym]["_meta"]})


@api_login_required
@require_http_methods(["GET", "POST"])
def predict_all(request):
    sym = normalise_symbol(param(request, "symbol", ""))
    try:
        h = int(param(request, "horizon", 5))
    except (TypeError, ValueError):
        return err("horizon must be 5, 20 or 60")
    if h not in (5, 20, 60):
        return err("horizon must be 5, 20 or 60")
    try:
        res = get_forecaster().predict_many([sym], horizons=(h,))
    except ArtifactsMissing as e:
        return err(str(e), 503)
    except providers.DataUnavailable as e:
        return err(str(e), 404)
    if sym not in res:
        return err(f"insufficient history for {sym}", 404)
    _log_predictions(sym, res[sym], (h,))
    fc = get_forecaster()
    hist = {m: (fc.metrics.get(m, {}).get(str(h), {}) or {}) for m in res[sym][h]}
    return ok({"symbol": sym, "horizon": h, **res[sym]["_meta"], "predictions": res[sym][h],
               "trackRecord": fc.track_record(sym, h),
               "ensembleMembers": (fc.meta or {}).get("ensemble_members", []),
               "testAccuracy": {m: {"accuracy": v.get("accuracy"), "auc": v.get("auc"),
                                     "highConfAccuracy": v.get("high_conf_accuracy"),
                                     "volCorr": v.get("vol_corr")} for m, v in hist.items()}})


@api_login_required
def metrics(request):
    fc = get_forecaster()
    meta = fc.meta or {}
    return ok({"metrics": fc.metrics, "importance": meta.get("importance", {}),
               "weights": meta.get("ensemble_weights", {}), "splits": meta.get("splits"),
               "trainedAt": meta.get("trained_at"), "labelledEnd": meta.get("labelled_end"),
               "models": meta.get("models", {})})


@staff_member_required
@require_http_methods(["POST"])
def reload_models(request):
    fc = get_forecaster()
    fc.reload()
    fc.panel(refresh=True)
    return ok({"status": "reloaded", "modelsLoaded": len(fc.loaded_models())})


@login_required
def model_lab(request):
    fc = get_forecaster()
    live = PredictionLog.objects.exclude(correct=None)
    live_stats = {}
    for h in (5, 20, 60):
        q = live.filter(horizon=h)
        n = q.count()
        if n:
            live_stats[h] = {"n": n, "accuracy": round(100 * q.filter(correct=True).count() / n, 1)}
    return render(request, "forecasting/model_lab.html",
                  {"nav": "models", "meta": fc.meta or {}, "ready": fc.ready, "live_stats": live_stats,
                   "pending": PredictionLog.objects.filter(correct=None).count()})
