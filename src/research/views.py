from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.api import api_login_required, err, ok
from forecasting.ml.inference import ArtifactsMissing
from market import providers
from market.universe import PILOT_UNIVERSE, STOCKS, normalise_symbol

from . import correlation, fusion
from .models import ResearchBrief


def _org(user):
    try:
        return user.profile.organization
    except Exception:
        raise Http404("User is not attached to an organisation")


@api_login_required
@require_GET
def brief_api(request, symbol):
    try:
        h = max(1, min(120, int(request.GET.get("horizon", 20))))
        data = fusion.build_brief(symbol, h, include_news=request.GET.get("news", "1") != "0")
        data.pop("quote", None)
        return ok(data)
    except ArtifactsMissing as e:
        return err(str(e), 503)
    except (providers.DataUnavailable, ValueError) as e:
        return err(str(e), 404)


@api_login_required
@require_GET
def correlation_api(request):
    syms = [normalise_symbol(s) for s in request.GET.get("symbols", "").split(",") if s] or PILOT_UNIVERSE
    try:
        window = max(30, min(500, int(request.GET.get("window", 120))))
    except ValueError:
        window = 120
    return ok(correlation.correlation_map(syms, window))


@login_required
def brief_list(request):
    org = _org(request.user)
    briefs = ResearchBrief.objects.filter(organization=org).select_related("created_by", "reviewer")[:100]
    return render(request, "research/brief_list.html",
                  {"briefs": briefs, "nav": "research", "universe": sorted(STOCKS), "pilot": PILOT_UNIVERSE})


@login_required
@require_POST
def brief_create(request):
    sym = normalise_symbol(request.POST.get("symbol", ""))
    try:
        h = max(1, min(120, int(request.POST.get("horizon", 20))))
        data = fusion.build_brief(sym, h)
        b = fusion.save_brief(data, request.user)
    except ArtifactsMissing as e:
        messages.error(request, str(e))
        return redirect("brief_list")
    except (providers.DataUnavailable, ValueError) as e:
        messages.error(request, f"Could not build brief: {e}")
        return redirect("brief_list")
    return redirect("brief_detail", pk=b.pk)


@login_required
def brief_detail(request, pk):
    b = get_object_or_404(ResearchBrief, pk=pk, organization=_org(request.user))
    fused = (b.signals or {}).get("fused") or {}
    if fused.get("gauge_pct") is not None:
        gauge_pct = fused["gauge_pct"]
        signal_tier = fused["signal_tier"]
        signal_label = fused["signal_label"]
        components = fused.get("components", {})
    else:
        rel = (b.signals or {}).get("relation", {})
        sent = (b.signals or {}).get("sentiment", {})
        res = fusion.compute_fused_signal(
            p_model=b.probability_up or 0.5,
            dl_mean=b.probability_up or 0.5,
            rel20=float(rel.get("rel_ret_20") or 0.0),
            sec_rel=float(rel.get("sector_rel_20") or 0.0),
            sent_score=float(sent.get("score") or 0.0),
            sent_count=int(sent.get("count") or 0),
            med_ens=0.68,
            med_dl=0.55,
        )
        gauge_pct, signal_tier, signal_label = res["gauge_pct"], res["signal_tier"], res["signal_label"]
        components = res["components"]
    prob_pct = max(2, min(98, round((b.probability_up or 0.5) * 100)))
    return render(
        request,
        "research/brief_detail.html",
        {
            "b": b,
            "nav": "research",
            "signal_tier": signal_tier,
            "signal_label": signal_label,
            "gauge_pct": gauge_pct,
            "prob_pct": prob_pct,
            "fused_components": components,
        },
    )


@login_required
@require_POST
def brief_review(request, pk):
    b = get_object_or_404(ResearchBrief, pk=pk, organization=_org(request.user))
    decision = request.POST.get("decision")
    if decision not in ("approved", "rejected"):
        messages.error(request, "Choose approve or reject.")
        return redirect("brief_detail", pk=pk)
    if b.created_by_id == request.user.id and request.user.profile.role != "admin":
        messages.error(request, "Four-eyes rule: a brief must be reviewed by someone other than its creator.")
        return redirect("brief_detail", pk=pk)
    b.status = decision
    b.reviewer = request.user
    b.review_note = request.POST.get("note", "")
    b.reviewed_at = timezone.now()
    b.save()
    messages.success(request, f"Brief {decision}.")
    return redirect("brief_detail", pk=pk)


@login_required
def correlation_page(request):
    return render(request, "research/correlation.html", {"nav": "correlation", "pilot": PILOT_UNIVERSE})
