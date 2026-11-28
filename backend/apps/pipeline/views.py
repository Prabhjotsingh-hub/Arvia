from rest_framework import mixins, viewsets
from rest_framework.response import Response

from apps.core.mixins import OrgScopedMixin
from apps.core.permissions import role_required
from apps.pipeline.models import PipelineRun
from apps.pipeline.orchestrator import ALL_STAGES, PipelineOrchestrator
from apps.pipeline.serializers import (
    PipelineRunListSerializer, PipelineRunSerializer, PipelineTriggerSerializer,
)
from apps.pipeline.tasks import run_pipeline_task
from rest_framework.decorators import action


class PipelineRunViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [role_required("admin", "analyst", allow_safe=True)]
    filterset_fields = ["status", "trigger"]
    ordering_fields = ["created_at", "latency_ms"]

    def get_queryset(self):
        queryset = PipelineRun.objects.all()
        if self.action == "retrieve":
            queryset = queryset.prefetch_related("stages")
        return self.scope_to_org(queryset)

    def get_serializer_class(self):
        return PipelineRunSerializer if self.action in {"retrieve", "create"} else PipelineRunListSerializer

    def create(self, request):
        serializer = PipelineTriggerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        params = {k: data[k] for k in ("symbols", "horizons", "stages") if k in data}
        if "as_of" in data:
            params["as_of"] = data["as_of"].isoformat()
        run = PipelineRun.objects.create(
            organization=request.user.organization,
            triggered_by=request.user,
            trigger=PipelineRun.Trigger.MANUAL,
            params=params,
        )
        if data["wait"]:
            PipelineOrchestrator(run).execute()
            run.refresh_from_db()
            return Response(PipelineRunSerializer(run).data, status=201)
        run_pipeline_task.delay(str(run.pk))
        return Response(PipelineRunSerializer(run).data, status=202)

    @action(detail=False, methods=["get"])
    def stages(self, request):
        return Response({"stages": list(ALL_STAGES)})

    @action(detail=False, methods=["get"])
    def latency(self, request):
        runs = list(self.get_queryset().filter(status__in=["success", "partial"]).order_by("-created_at")[:50])
        values = sorted(r.latency_ms for r in runs if r.latency_ms is not None)
        if not values:
            return Response({"count": 0})

        def pct(p):
            return values[min(len(values) - 1, int(p * len(values)))]

        return Response(
            {
                "count": len(values),
                "p50_ms": pct(0.5),
                "p90_ms": pct(0.9),
                "max_ms": values[-1],
                "within_budget_share": sum(1 for r in runs if r.within_budget) / len(runs),
            }
        )
