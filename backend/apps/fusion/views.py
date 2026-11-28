import csv
import json

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters import rest_framework as filters
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.models import AuditLog
from apps.core.permissions import role_required
from apps.fusion.models import AnalystReview, ResearchBrief
from apps.fusion.serializers import (
    BriefListSerializer, BriefSerializer, GenerateSerializer, ReviewCreateSerializer,
)
from apps.marketdata.selectors import companies_for_org

RISK_CATEGORIES = ["VOLATILITY", "REGIME", "DISAGREEMENT", "MODEL_UNCERTAINTY", "STALE_DATA", "NEWS_COVERAGE", "CONCENTRATION", "LOW_CONFIDENCE"]


class BriefFilter(filters.FilterSet):
    symbol = filters.CharFilter(field_name="company__symbol")
    sector = filters.CharFilter(field_name="company__sector", lookup_expr="iexact")
    since = filters.DateFilter(field_name="as_of_date", lookup_expr="gte")
    until = filters.DateFilter(field_name="as_of_date", lookup_expr="lte")
    min_confidence = filters.NumberFilter(field_name="confidence", lookup_expr="gte")
    max_confidence = filters.NumberFilter(field_name="confidence", lookup_expr="lte")
    min_risk = filters.NumberFilter(field_name="max_risk_severity", lookup_expr="gte")

    class Meta:
        model = ResearchBrief
        fields = ["symbol", "sector", "horizon", "direction_label", "confidence_band", "review_status", "is_current"]


class BriefViewSet(viewsets.ReadOnlyModelViewSet):
    filterset_class = BriefFilter
    search_fields = ["company__symbol", "company__name"]
    ordering_fields = ["as_of_date", "confidence", "view_score", "max_risk_severity", "created_at"]

    def get_queryset(self):
        companies = companies_for_org(self.request.user.organization)
        queryset = ResearchBrief.objects.filter(company__in=companies).select_related("company")
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("reviews__reviewer")
        return queryset

    def get_serializer_class(self):
        return BriefSerializer if self.action == "retrieve" else BriefListSerializer

    def _latest_per_company(self, horizon):
        queryset = self.get_queryset().filter(is_current=True, horizon=horizon).order_by("company_id", "-as_of_date", "-version")
        seen, rows = set(), []
        for brief in queryset:
            if brief.company_id in seen:
                continue
            seen.add(brief.company_id)
            rows.append(brief)
        return rows

    @action(detail=False, methods=["get"])
    def latest(self, request):
        from django.conf import settings

        horizon = int(request.query_params.get("horizon", settings.ARVIA["PRIMARY_HORIZON"]))
        rows = sorted(self._latest_per_company(horizon), key=lambda b: (b.confidence, b.max_risk_severity), reverse=True)
        return Response(BriefListSerializer(rows, many=True).data)

    @action(detail=False, methods=["get"])
    def heatmap(self, request):
        from django.conf import settings

        horizon = int(request.query_params.get("horizon", settings.ARVIA["PRIMARY_HORIZON"]))
        rows = []
        for brief in self._latest_per_company(horizon):
            severities = {code: 0 for code in RISK_CATEGORIES}
            for risk in brief.risks:
                severities[risk["code"]] = max(severities.get(risk["code"], 0), risk["severity"])
            rows.append(
                {
                    "symbol": brief.company.symbol,
                    "sector": brief.company.sector,
                    "confidence": brief.confidence,
                    "direction_label": brief.direction_label,
                    "max_severity": brief.max_risk_severity,
                    "severities": severities,
                }
            )
        return Response({"categories": RISK_CATEGORIES, "rows": rows})

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        brief = self.get_object()
        versions = ResearchBrief.objects.filter(company=brief.company, horizon=brief.horizon).order_by("-as_of_date", "-version")[:60]
        return Response(BriefListSerializer(versions, many=True).data)

    @action(detail=False, methods=["get"])
    def export(self, request):
        fmt = request.query_params.get("format", "json")
        queryset = self.filter_queryset(self.get_queryset()).filter(is_current=True)[:500]
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="brief.export",
            payload={"format": fmt, "count": len(queryset)},
        )
        if fmt == "csv":
            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = 'attachment; filename="arvia_briefs.csv"'
            writer = csv.writer(response)
            writer.writerow(["symbol", "as_of", "horizon", "view", "view_score", "confidence", "band", "max_risk", "review_status", "disclosure"])
            for b in queryset:
                writer.writerow([b.company.symbol, b.as_of_date, b.horizon, b.direction_label, round(b.view_score, 4), round(b.confidence, 4), b.confidence_band, b.max_risk_severity, b.review_status, b.disclosure])
            return response
        payload = BriefSerializer(queryset, many=True).data
        response = HttpResponse(json.dumps(payload, default=str), content_type="application/json")
        response["Content-Disposition"] = 'attachment; filename="arvia_briefs.json"'
        return response

    @action(detail=True, methods=["post"], permission_classes=[role_required("admin", "analyst")])
    def review(self, request, pk=None):
        brief = self.get_object()
        serializer = ReviewCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = AnalystReview.objects.create(
            brief=brief,
            reviewer=request.user,
            organization=request.user.organization,
            decision=serializer.validated_data["decision"],
            notes=serializer.validated_data.get("notes", ""),
        )
        brief.review_status = review.decision
        brief.save(update_fields=["review_status", "updated_at"])
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="brief.review",
            object_type="research_brief", object_id=brief.pk,
            payload={"decision": review.decision, "notes": review.notes[:500]},
        )
        return Response(BriefSerializer(brief).data)

    @action(detail=False, methods=["post"], permission_classes=[role_required("admin", "analyst")])
    def generate(self, request):
        from apps.pipeline.models import PipelineRun
        from apps.pipeline.orchestrator import PipelineOrchestrator

        serializer = GenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        company = get_object_or_404(companies_for_org(request.user.organization), symbol=data["symbol"])
        horizons = [data["horizon"]] if data.get("horizon") else None
        stages = None if data["refresh"] else ["build_digests", "forecast", "correlation", "fusion"]
        run = PipelineRun.objects.create(
            organization=request.user.organization,
            triggered_by=request.user,
            trigger=PipelineRun.Trigger.MANUAL,
            params={"symbols": [company.symbol], "horizons": horizons, "stages": stages, "as_of": timezone.localdate().isoformat()},
        )
        PipelineOrchestrator(run).execute()
        brief = ResearchBrief.objects.filter(company=company, is_current=True).order_by("-as_of_date", "-created_at").first()
        if brief is None:
            return Response({"run_id": str(run.pk), "status": run.status}, status=202)
        return Response(BriefSerializer(brief).data, status=201)
