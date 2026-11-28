from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters import rest_framework as filters
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.core.permissions import role_required
from apps.forecasting.models import Forecast, ModelVersion
from apps.forecasting.serializers import (
    ForecastListSerializer, ForecastSerializer, ModelVersionSerializer, RunForecastSerializer,
)
from apps.forecasting.services import ForecastService
from apps.marketdata.selectors import companies_for_org


class ForecastFilter(filters.FilterSet):
    symbol = filters.CharFilter(field_name="company__symbol")
    since = filters.DateFilter(field_name="as_of", lookup_expr="gte")
    until = filters.DateFilter(field_name="as_of", lookup_expr="lte")
    regime = filters.CharFilter()

    class Meta:
        model = Forecast
        fields = ["symbol", "horizon", "direction", "regime"]


class ForecastViewSet(viewsets.ReadOnlyModelViewSet):
    filterset_class = ForecastFilter
    ordering_fields = ["as_of", "agreement", "expected_return"]

    def get_queryset(self):
        companies = companies_for_org(self.request.user.organization)
        queryset = Forecast.objects.filter(company__in=companies).select_related("company")
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("predictions")
        return queryset

    def get_serializer_class(self):
        return ForecastSerializer if self.action == "retrieve" else ForecastListSerializer

    @action(detail=False, methods=["get"])
    def latest(self, request):
        horizon = int(request.query_params.get("horizon", 5))
        seen, rows = set(), []
        for forecast in self.get_queryset().filter(horizon=horizon).order_by("company_id", "-as_of"):
            if forecast.company_id in seen:
                continue
            seen.add(forecast.company_id)
            rows.append(forecast)
        return Response(ForecastListSerializer(rows, many=True).data)


class RunForecastView(APIView):
    permission_classes = [role_required("admin", "analyst")]

    def post(self, request):
        serializer = RunForecastSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        company = get_object_or_404(companies_for_org(request.user.organization), symbol=data["symbol"])
        service = ForecastService()
        as_of = data.get("as_of") or timezone.localdate()
        if data["persist"]:
            forecast = service.forecast(company, data.get("horizon"), as_of)
            AuditLog.record(
                organization=request.user.organization, user=request.user, action="forecast.run",
                object_type="forecast", object_id=forecast.pk, payload={"symbol": company.symbol},
            )
            return Response(ForecastSerializer(forecast).data, status=201)
        result = service.compute(company, data.get("horizon"), as_of)
        return Response(
            {
                "symbol": company.symbol,
                "label": result.label,
                "prob_up": result.prob_up,
                "prob_down": result.prob_down,
                "expected_return": result.expected_return,
                "agreement": result.agreement,
                "regime": result.regime,
                "models_used": result.models_used,
            }
        )


class ModelVersionViewSet(viewsets.ModelViewSet):
    serializer_class = ModelVersionSerializer
    queryset = ModelVersion.objects.all()
    permission_classes = [role_required("admin", allow_safe=True)]
    filterset_fields = ["market", "horizon", "runtime", "is_active", "family"]
    search_fields = ["name", "family"]

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        version = self.get_object()
        version.is_active = True
        version.save(update_fields=["is_active", "updated_at"])
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="model.activate",
            object_type="model_version", object_id=version.pk, payload={"name": str(version)},
        )
        return Response(ModelVersionSerializer(version).data)

    @action(detail=True, methods=["post"])
    def deactivate(self, request, pk=None):
        version = self.get_object()
        version.is_active = False
        version.save(update_fields=["is_active", "updated_at"])
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="model.deactivate",
            object_type="model_version", object_id=version.pk, payload={"name": str(version)},
        )
        return Response(ModelVersionSerializer(version).data)
