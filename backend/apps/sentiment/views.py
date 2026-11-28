from django_filters import rest_framework as filters
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import role_required
from apps.marketdata.selectors import companies_for_org
from apps.sentiment.engine import get_engine
from apps.sentiment.models import SentimentDigest
from apps.sentiment.serializers import AnalyzeSerializer, DigestSerializer


class DigestFilter(filters.FilterSet):
    symbol = filters.CharFilter(field_name="company__symbol")
    since = filters.DateFilter(field_name="date", lookup_expr="gte")
    until = filters.DateFilter(field_name="date", lookup_expr="lte")

    class Meta:
        model = SentimentDigest
        fields = ["symbol", "date"]


class DigestViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DigestSerializer
    filterset_class = DigestFilter
    ordering_fields = ["date", "weighted_score", "n_items"]

    def get_queryset(self):
        companies = companies_for_org(self.request.user.organization)
        return SentimentDigest.objects.filter(company__in=companies).select_related("company")

    @action(detail=False, methods=["get"])
    def latest(self, request):
        seen, rows = set(), []
        for digest in self.get_queryset().order_by("company_id", "-date"):
            if digest.company_id in seen:
                continue
            seen.add(digest.company_id)
            rows.append(digest)
        return Response(DigestSerializer(rows, many=True).data)


class AnalyzeView(APIView):
    permission_classes = [role_required("admin", "analyst")]

    def post(self, request):
        serializer = AnalyzeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        texts = serializer.validated_data["texts"]
        engine = get_engine()
        results = engine.score_batch(texts)
        return Response(
            {
                "model": engine.name,
                "results": [
                    {
                        "text": text,
                        "label": r.label,
                        "positive": r.positive,
                        "neutral": r.neutral,
                        "negative": r.negative,
                        "score": r.positive - r.negative,
                    }
                    for text, r in zip(texts, results)
                ],
            }
        )
