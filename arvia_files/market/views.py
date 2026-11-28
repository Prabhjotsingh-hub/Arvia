from django.views.decorators.http import require_GET

from core.api import api_login_required, err, ok

from . import news, providers, services, universe


@api_login_required
@require_GET
def search(request):
    return ok({"results": universe.search(request.GET.get("q", ""))})


@api_login_required
@require_GET
def quote(request, symbol):
    try:
        q = services.quote(symbol)
        q.update(providers.get_fundamentals(symbol))
        return ok(q)
    except providers.DataUnavailable as e:
        return err(str(e), 404)


@api_login_required
@require_GET
def chart(request, symbol):
    try:
        return ok(services.chart(symbol, request.GET.get("range", "6M")))
    except providers.DataUnavailable as e:
        return err(str(e), 404)


@api_login_required
@require_GET
def snapshot(request):
    return ok({"indices": services.market_snapshot()})


@api_login_required
@require_GET
def news_view(request, symbol):
    return ok(news.fetch_headlines(symbol))


@api_login_required
@require_GET
def close_brief(request):
    syms = [s for s in request.GET.get("symbols", "").split(",") if s] or universe.DEFAULT_WATCHLIST
    return ok(services.close_brief([universe.normalise_symbol(s) for s in syms][:8]))


@api_login_required
@require_GET
def drawdowns(request):
    sym = request.GET.get("symbol", "NIFTY50")
    try:
        thr = float(request.GET.get("threshold", 10)) / 100
    except ValueError:
        thr = 0.10
    return ok({"symbol": sym, "episodes": services.drawdown_episodes(sym, thr)})
