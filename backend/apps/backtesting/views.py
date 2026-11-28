import uuid

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.audit.models import AuditLog
from apps.backtesting.engine import create_run
from apps.backtesting.models import BacktestRun
from apps.backtesting.serializers import BacktestCreateSerializer, BacktestListSerializer, BacktestSerializer
from apps.backtesting.tasks import run_backtest_task
from apps.core.exceptions import DomainError
from apps.core.mixins import OrgScopedMixin
from apps.core.permissions import role_required
from apps.fusion.models import CalibrationProfile


class BacktestViewSet(OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [role_required("admin", "analyst", allow_safe=True)]
    filterset_fields = ["status", "mode", "group_id"]
    ordering_fields = ["created_at", "trial_number"]

    def get_queryset(self):
        return self.scope_to_org(BacktestRun.objects.all())

    def get_serializer_class(self):
        return BacktestSerializer if self.action == "retrieve" else BacktestListSerializer

    def _launch(self, request, serializer, mode, group_id=None, suffix=""):
        data = serializer.validated_data
        run = create_run(
            organization=request.user.organization,
            user=request.user,
            name=f"{data['name']}{suffix}",
            mode=mode,
            config=serializer.config(),
            symbols=data["symbols"],
            group_id=group_id,
        )
        run_backtest_task.delay(str(run.pk))
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="backtest.launch",
            object_type="backtest", object_id=run.pk, payload={"mode": mode, "trial": run.trial_number},
        )
        return run

    def create(self, request):
        serializer = BacktestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        run = self._launch(request, serializer, serializer.validated_data["mode"])
        return Response(BacktestListSerializer(run).data, status=202)

    create.throttle_classes = [ScopedRateThrottle]
    create.throttle_scope = "heavy"

    @action(detail=False, methods=["post"], throttle_classes=[ScopedRateThrottle], throttle_scope="heavy")
    def compare(self, request):
        serializer = BacktestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group_id = uuid.uuid4()
        runs = [
            self._launch(request, serializer, mode, group_id, f" [{mode}]")
            for mode, _ in BacktestRun.Mode.choices
        ]
        return Response(
            {"group_id": str(group_id), "runs": BacktestListSerializer(runs, many=True).data}, status=202
        )

    @action(detail=False, methods=["get"], url_path=r"comparison/(?P<group_id>[0-9a-f-]+)")
    def comparison(self, request, group_id=None):
        runs = list(self.get_queryset().filter(group_id=group_id))
        if not runs:
            raise DomainError("Unknown comparison group.")
        rows = {r.mode: {"status": r.status, **{k: r.metrics.get(k) for k in ("sharpe", "dsr", "total_return", "max_drawdown", "directional_accuracy", "ece")}} for r in runs}
        done = {m: v for m, v in rows.items() if v["status"] == "success"}
        verdict = None
        if "fused" in done and len(done) > 1:
            baselines = {m: v for m, v in done.items() if m != "fused"}
            best_single = max(baselines.items(), key=lambda kv: kv[1]["sharpe"] or -99)
            verdict = {
                "fused_sharpe": done["fused"]["sharpe"],
                "best_single_signal": best_single[0],
                "best_single_sharpe": best_single[1]["sharpe"],
                "fused_outperforms": (done["fused"]["sharpe"] or -99) > (best_single[1]["sharpe"] or -99),
            }
        return Response({"group_id": group_id, "modes": rows, "verdict": verdict})

    @action(detail=True, methods=["post"], permission_classes=[role_required("admin")])
    def activate_calibration(self, request, pk=None):
        run = self.get_object()
        bins = (run.calibration or {}).get("bins")
        if run.status != BacktestRun.Status.SUCCESS or not bins or len(bins) < 3:
            raise DomainError("This run has no usable calibration bins.")
        CalibrationProfile.objects.filter(is_active=True).update(is_active=False)
        profile = CalibrationProfile.objects.create(
            name=f"{run.name} calibration",
            bins=bins,
            metrics={"ece": run.calibration.get("ece"), "brier": run.calibration.get("brier")},
            source_backtest=run,
            is_active=True,
        )
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="calibration.activate",
            object_type="calibration_profile", object_id=profile.pk, payload={"source_backtest": str(run.pk)},
        )
        return Response({"profile_id": str(profile.pk), "bins": len(bins)})
