from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from market import providers, services
from market.universe import DEFAULT_WATCHLIST, PILOT_UNIVERSE, STOCKS, company_name, normalise_symbol

from .api import api_login_required, body, err, ok
from .models import Holding, WatchlistItem


def _ensure_watchlist(user):
    if not WatchlistItem.objects.filter(user=user).exists():
        WatchlistItem.objects.bulk_create(
            [WatchlistItem(user=user, symbol=s, position=i) for i, s in enumerate(DEFAULT_WATCHLIST)])
    return list(WatchlistItem.objects.filter(user=user).values_list("symbol", flat=True))


@login_required
def dashboard(request):
    wl = _ensure_watchlist(request.user)
    sym = normalise_symbol(request.GET.get("symbol") or (wl[0] if wl else "RELIANCE"))
    return render(request, "core/dashboard.html", {"symbol": sym, "watchlist": wl, "nav": "dashboard"})


@login_required
def tools(request):
    sym = normalise_symbol(request.GET.get("symbol") or "RELIANCE")
    return render(request, "core/tools.html", {"symbol": sym, "nav": "tools"})


@login_required
def disclosure(request):
    if request.method == "POST":
        p = request.user.profile
        p.accepted_disclosure_at = timezone.now()
        p.save(update_fields=["accepted_disclosure_at"])
    return render(request, "core/disclosure.html", {"nav": "about"})


def csrf_failure(request, reason=""):
    """Redirect cleanly instead of showing Django's 403 CSRF page on stale tabs/back navigation."""
    if getattr(request, "user", None) and request.user.is_authenticated:
        return redirect("dashboard")
    messages.info(request, "Session refreshed — please sign in again.")
    return redirect("login")


@api_login_required
@require_http_methods(["GET", "POST", "DELETE"])
def watchlist_api(request):
    user = request.user
    if request.method == "POST":
        sym = normalise_symbol(body(request).get("symbol", ""))
        if sym not in STOCKS:
            return err(f"{sym} is not in the ARVIA coverage universe")
        n = WatchlistItem.objects.filter(user=user).count()
        WatchlistItem.objects.get_or_create(user=user, symbol=sym, defaults={"position": n})
    elif request.method == "DELETE":
        sym = normalise_symbol(body(request).get("symbol") or request.GET.get("symbol", ""))
        WatchlistItem.objects.filter(user=user, symbol=sym).delete()
    syms = _ensure_watchlist(user)
    items = []
    for s in syms:
        try:
            q = services.quote(s)
            items.append({"symbol": s, "name": q["name"], "price": q["price"], "changePct": q["changePct"],
                          "direction": q["direction"]})
        except providers.DataUnavailable:
            items.append({"symbol": s, "name": company_name(s), "price": None, "changePct": None, "direction": ""})
    return ok({"items": items, "pilot": PILOT_UNIVERSE})


@api_login_required
@require_http_methods(["GET", "POST", "DELETE"])
def holdings_api(request):
    user = request.user
    if request.method == "POST":
        d = body(request)
        sym = normalise_symbol(d.get("symbol", ""))
        try:
            qty, cost = Decimal(str(d.get("quantity"))), Decimal(str(d.get("avg_cost")))
        except (InvalidOperation, TypeError):
            return err("quantity and avg_cost must be numbers")
        if sym not in STOCKS or qty <= 0 or cost <= 0:
            return err("invalid holding")
        Holding.objects.create(user=user, symbol=sym, quantity=qty, avg_cost=cost)
    elif request.method == "DELETE":
        Holding.objects.filter(user=user, id=body(request).get("id") or request.GET.get("id")).delete()
    rows, tot_cost, tot_val = [], 0.0, 0.0
    for h in Holding.objects.filter(user=user):
        try:
            ltp = services.quote(h.symbol)["price"]
        except providers.DataUnavailable:
            ltp = None
        cost = float(h.quantity) * float(h.avg_cost)
        val = float(h.quantity) * ltp if ltp else None
        tot_cost += cost
        tot_val += val or cost
        rows.append({"id": h.id, "symbol": h.symbol, "quantity": float(h.quantity), "avgCost": float(h.avg_cost),
                     "ltp": ltp, "pnl": round(val - cost, 2) if val else None,
                     "pnlPct": round(100 * (val / cost - 1), 2) if val else None})
    return ok({"items": rows, "totalCost": round(tot_cost, 2), "totalValue": round(tot_val, 2),
               "pnl": round(tot_val - tot_cost, 2)})


@login_required
def daily_digest(request):
    from forecasting.ml.inference import ArtifactsMissing
    from forecasting.views import scan_universe

    wl = _ensure_watchlist(request.user)
    snap = {s["symbol"]: s for s in services.market_snapshot()}
    nifty = snap.get("NIFTY50")
    vix = snap.get("INDIAVIX")
    sectors = sorted([s for k, s in snap.items() if k not in ("NIFTY50", "INDIAVIX")], key=lambda x: x["changePct"])
    top_sector = sectors[-1] if sectors else None
    bot_sector = sectors[0] if sectors else None
    try:
        cb = services.close_brief(wl)
        market_wrap = cb.get("headline", "")
    except Exception:
        market_wrap = ""

    scan_map = {}
    top_bullish, top_cautious, as_of = [], [], ""
    try:
        sc = scan_universe(20)
        as_of = sc.get("asOf", "")
        all_rows = sc.get("rows", [])
        scan_map = {r["symbol"]: r for r in all_rows}
        top_bullish = all_rows[:3]
        top_cautious = list(reversed(all_rows[-3:])) if len(all_rows) >= 3 else []
    except ArtifactsMissing:
        pass

    watchlist_rows = []
    for sym in wl:
        try:
            q = services.quote(sym)
        except providers.DataUnavailable:
            q = {"name": company_name(sym), "price": None, "changePct": None, "direction": ""}
        s_row = scan_map.get(sym, {})
        watchlist_rows.append({
            "symbol": sym,
            "name": q["name"],
            "price": q["price"],
            "changePct": q["changePct"],
            "direction": q["direction"],
            "probPct": s_row.get("probPct"),
            "gaugePct": s_row.get("gaugePct"),
            "tier": s_row.get("tier", "balanced"),
            "signalLabel": s_row.get("signalLabel", "—"),
            "riskLevel": s_row.get("riskLevel", "—"),
            "sentiment": s_row.get("sentiment", {"label": "no news", "score": 0, "count": 0}),
        })

    return render(request, "core/digest.html", {
        "nav": "digest",
        "as_of": as_of or (nifty["asOf"] if nifty else ""),
        "market_wrap": market_wrap,
        "nifty": nifty,
        "vix": vix,
        "top_sector": top_sector,
        "bot_sector": bot_sector,
        "watchlist_rows": watchlist_rows,
        "top_bullish": top_bullish,
        "top_cautious": top_cautious,
    })
