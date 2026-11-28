from datetime import date

from django_filters import rest_framework as filters
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.models import AuditLog
from apps.core.mixins import OrgScopedMixin
from apps.core.permissions import role_required
from apps.marketdata.models import Company, NewsItem, PriceBar, Watchlist
from apps.marketdata.selectors import companies_for_org
from apps.marketdata.serializers import (
    CompanySerializer, NewsItemSerializer, PriceBarSerializer, WatchlistSerializer,
)
from apps.marketdata.services import StalenessService
from apps.marketdata.tasks import ingest_news_task, ingest_prices_task


class CompanyViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = CompanySerializer
    filterset_fields = ["exchange", "sector", "is_pilot"]
    search_fields = ["symbol", "name", "sector"]
    ordering_fields = ["symbol", "name", "sector"]

    def get_queryset(self):
        return companies_for_org(self.request.user.organization)

    @action(detail=True, methods=["get"])
    def prices(self, request, pk=None):
        company = self.get_object()
        queryset = PriceBar.objects.filter(company=company).order_by("-date")
        start = request.query_params.get("start")
        end = request.query_params.get("end")
        if start:
            queryset = queryset.filter(date__gte=date.fromisoformat(start))
        if end:
            queryset = queryset.filter(date__lte=date.fromisoformat(end))
        limit = min(int(request.query_params.get("limit", 250)), 2000)
        data = list(queryset[:limit])[::-1]
        return Response(PriceBarSerializer(data, many=True).data)

    @action(detail=True, methods=["get"])
    def news(self, request, pk=None):
        company = self.get_object()
        queryset = NewsItem.objects.filter(company=company).select_related("sentiment")[:100]
        return Response(NewsItemSerializer(queryset, many=True).data)

    @action(detail=True, methods=["get"])
    def staleness(self, request, pk=None):
        return Response(StalenessService.report(self.get_object()))

    @action(detail=True, methods=["post"], permission_classes=[role_required("admin", "analyst")])
    def refresh(self, request, pk=None):
        company = self.get_object()
        prices = ingest_prices_task.delay(str(company.pk))
        news = ingest_news_task.delay(str(company.pk))
        return Response({"prices_task": prices.id, "news_task": news.id}, status=202)


class NewsFilter(filters.FilterSet):
    symbol = filters.CharFilter(field_name="company__symbol")
    label = filters.CharFilter(field_name="sentiment__label")
    since = filters.DateTimeFilter(field_name="published_at", lookup_expr="gte")
    until = filters.DateTimeFilter(field_name="published_at", lookup_expr="lte")

    class Meta:
        model = NewsItem
        fields = ["symbol", "label", "source"]


class NewsViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NewsItemSerializer
    filterset_class = NewsFilter
    search_fields = ["title", "summary"]
    ordering_fields = ["published_at"]

    def get_queryset(self):
        companies = companies_for_org(self.request.user.organization)
        return NewsItem.objects.filter(company__in=companies).select_related("company", "sentiment")


class WatchlistViewSet(
    OrgScopedMixin, mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    serializer_class = WatchlistSerializer
    permission_classes = [role_required("admin", "analyst", allow_safe=True)]

    def get_queryset(self):
        return self.scope_to_org(Watchlist.objects.select_related("company"))

    def perform_create(self, serializer):
        entry = serializer.save(organization=self.request.user.organization, added_by=self.request.user)
        AuditLog.record(
            organization=self.request.user.organization, user=self.request.user, action="watchlist.add",
            object_type="company", object_id=entry.company_id, payload={"symbol": entry.company.symbol},
        )

    def perform_destroy(self, instance):
        AuditLog.record(
            organization=self.request.user.organization, user=self.request.user, action="watchlist.remove",
            object_type="company", object_id=instance.company_id, payload={"symbol": instance.company.symbol},
        )
        instance.delete()
