from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.permissions import role_required
from apps.correlation.models import CorrelationSnapshot, PeerCorrelation
from apps.correlation.serializers import (
    BuildSerializer, PeerSerializer, SnapshotListSerializer, SnapshotSerializer,
)
from apps.correlation.services import CorrelationService
from apps.marketdata.selectors import companies_for_org


class SnapshotViewSet(viewsets.ReadOnlyModelViewSet):
    filterset_fields = ["window", "method", "breakdown_flag"]
    ordering_fields = ["as_of", "avg_correlation"]

    def get_queryset(self):
        companies = list(companies_for_org(self.request.user.organization).values_list("symbol", flat=True))
        queryset = CorrelationSnapshot.objects.all()
        allowed = set(companies)
        ids = [s.pk for s in queryset.only("id", "symbols") if set(s.symbols) <= allowed]
        return CorrelationSnapshot.objects.filter(pk__in=ids)

    def get_serializer_class(self):
        return SnapshotSerializer if self.action in {"retrieve", "latest"} else SnapshotListSerializer

    @action(detail=False, methods=["get"])
    def latest(self, request):
        snapshot = self.get_queryset().order_by("-as_of").first()
        if snapshot is None:
            raise DomainError("No correlation snapshot available yet.")
        return Response(SnapshotSerializer(snapshot).data)

    @action(detail=False, methods=["get"])
    def peers(self, request):
        symbol = request.query_params.get("symbol")
        snapshot = self.get_queryset().order_by("-as_of").first()
        if snapshot is None or not symbol:
            raise DomainError("Provide a symbol and ensure a snapshot exists.")
        rows = PeerCorrelation.objects.filter(snapshot=snapshot, company__symbol=symbol).select_related("company", "peer")
        return Response(PeerSerializer(rows, many=True).data)


class BuildView(APIView):
    permission_classes = [role_required("admin", "analyst")]

    def post(self, request):
        serializer = BuildSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        queryset = companies_for_org(request.user.organization)
        if data.get("symbols"):
            queryset = queryset.filter(symbol__in=data["symbols"])
        companies = list(queryset)
        _, snapshot = CorrelationService().run(
            companies,
            data.get("as_of") or timezone.localdate(),
            window=data.get("window"),
            method=data["method"],
        )
        return Response(SnapshotSerializer(snapshot).data, status=201)
