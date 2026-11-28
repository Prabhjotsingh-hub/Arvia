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
        h = int(request.GET.get("horizon", 20))
        data = fusion.build_brief(symbol, h, include_news=request.GET.get("news", "1") != "0")
        data.pop("quote", None)
        return ok(data)
    except ArtifactsMissing as e:
        return err(str(e), 503)
    except providers.DataUnavailable as e:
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
        h = int(request.POST.get("horizon", 20))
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
    return render(request, "research/brief_detail.html", {"b": b, "nav": "research"})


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
    b.status, b.reviewer, b.review_note, b.reviewed_at = decision, request.user, request.POST.get("note", ""), timezone.now()
    b.save()
    messages.success(request, f"Brief {decision}.")
    return redirect("brief_detail", pk=pk)


@login_required
def correlation_page(request):
    return render(request, "research/correlation.html", {"nav": "correlation", "pilot": PILOT_UNIVERSE})
