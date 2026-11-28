import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime

from django.conf import settings
from django.db import connection, connections
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.core.exceptions import DomainError
from apps.correlation.services import CorrelationService
from apps.forecasting.services import ForecastService
from apps.fusion.services import BriefService
from apps.marketdata.models import Company
from apps.marketdata.selectors import companies_for_org
from apps.marketdata.services import IngestionService
from apps.pipeline.models import PipelineRun, PipelineStageRun
from apps.sentiment.services import SentimentService

logger = logging.getLogger(__name__)

ALL_STAGES = (
    "ingest_prices",
    "ingest_news",
    "score_sentiment",
    "build_digests",
    "forecast",
    "correlation",
    "fusion",
)

Status = PipelineRun.Status


@dataclass
class PipelineContext:
    companies: list = field(default_factory=list)
    forecasts: dict = field(default_factory=dict)
    digests: dict = field(default_factory=dict)
    snapshot: object = None
    briefs: list = field(default_factory=list)
    events: list = field(default_factory=list)


def fan_out(func, items, key, workers):
    results, errors = {}, {}

    def call(item):
        try:
            return key(item), func(item), None
        except Exception as exc:
            logger.warning("task %s failed: %s", key(item), exc)
            return key(item), None, exc
        finally:
            if workers > 1:
                connections.close_all()

    if workers <= 1 or connection.vendor == "sqlite":
        outcomes = [call(item) for item in items]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(call, items))
    for name, value, error in outcomes:
        if error is None:
            results[name] = value
        else:
            errors[name] = error
    return results, errors


class PipelineOrchestrator:
    def __init__(self, run):
        self.run = run
        self.params = run.params or {}
        cfg = settings.ARVIA
        self.cfg = cfg
        self.horizons = self.params.get("horizons") or cfg["HORIZONS"]
        requested = self.params.get("stages") or list(ALL_STAGES)
        self.stages = [s for s in ALL_STAGES if s in requested]
        self.as_of = date.fromisoformat(self.params["as_of"]) if self.params.get("as_of") else timezone.localdate()
        self.workers = cfg["PIPELINE_WORKERS"]
        self.ctx = PipelineContext()

    def resolve_universe(self):
        symbols = self.params.get("symbols")
        queryset = Company.objects.filter(is_active=True)
        if symbols:
            queryset = queryset.filter(symbol__in=symbols)
        elif self.run.organization_id:
            queryset = companies_for_org(self.run.organization)
        else:
            queryset = queryset.filter(is_pilot=True)
        return list(queryset.order_by("symbol")[: self.cfg["MAX_UNIVERSE"]])

    def execute(self):
        started = time.perf_counter()
        self.run.status = Status.RUNNING
        self.run.started_at = timezone.now()
        self.run.save(update_fields=["status", "started_at", "updated_at"])
        outcomes = []
        try:
            self.ctx.companies = self.resolve_universe()
            if not self.ctx.companies:
                raise DomainError("No companies resolved for this pipeline run.")
            for order, name in enumerate(self.stages):
                outcomes.append(self._run_stage(order, name))
            if Status.FAILED in outcomes and "fusion" in self.stages and not self.ctx.briefs:
                final = Status.FAILED
            elif all(o == Status.SUCCESS for o in outcomes):
                final = Status.SUCCESS
            else:
                final = Status.PARTIAL
            self.run.error = ""
        except Exception as exc:
            logger.exception("pipeline run %s crashed", self.run.pk)
            final = Status.FAILED
            self.run.error = str(exc)
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.run.status = final
        self.run.finished_at = timezone.now()
        self.run.latency_ms = elapsed_ms
        self.run.within_budget = elapsed_ms <= self.cfg["LATENCY_BUDGET_SECONDS"] * 1000
        summary = {
            "companies": [c.symbol for c in self.ctx.companies],
            "horizons": self.horizons,
            "briefs": len(self.ctx.briefs),
            "stages": dict(zip(self.stages, outcomes)),
        }
        event_at = self.params.get("event_published_at")
        if event_at:
            published = datetime.fromisoformat(event_at)
            summary["event_to_brief_seconds"] = round((timezone.now() - published).total_seconds(), 1)
        self.run.summary = summary
        self.run.save()
        AuditLog.record(
            organization=self.run.organization,
            user=self.run.triggered_by,
            action="pipeline.run",
            object_type="pipeline_run",
            object_id=self.run.pk,
            payload={"status": final, "latency_ms": round(elapsed_ms, 1), "briefs": len(self.ctx.briefs)},
        )
        return self.run

    def _run_stage(self, order, name):
        stage = PipelineStageRun.objects.create(
            run=self.run, name=name, order=order, status=Status.RUNNING, started_at=timezone.now()
        )
        t0 = time.perf_counter()
        try:
            detail = getattr(self, f"stage_{name}")()
            status = Status.PARTIAL if detail.get("errors") else Status.SUCCESS
            error = ""
        except Exception as exc:
            logger.exception("stage %s failed", name)
            detail, status, error = {}, Status.FAILED, str(exc)
        stage.status = status
        stage.detail = detail
        stage.error = error
        stage.finished_at = timezone.now()
        stage.duration_ms = (time.perf_counter() - t0) * 1000
        stage.save()
        return status

    @staticmethod
    def _errors(errors):
        return {k: str(v)[:300] for k, v in errors.items()}

    def stage_ingest_prices(self):
        service = IngestionService()
        results, errors = fan_out(service.ingest_prices, self.ctx.companies, lambda c: c.symbol, self.workers)
        return {"ok": len(results), "rows": sum(r["rows"] for r in results.values()), "errors": self._errors(errors)}

    def stage_ingest_news(self):
        service = IngestionService()
        results, errors = fan_out(service.ingest_news, self.ctx.companies, lambda c: c.symbol, self.workers)
        return {"ok": len(results), "new_items": sum(r["new"] for r in results.values()), "errors": self._errors(errors)}

    def stage_score_sentiment(self):
        result = SentimentService().score_pending(limit=1000)
        self.ctx.events = result["events"]
        return {"scored": result["scored"], "model": result["model"], "events": len(result["events"]), "errors": {}}

    def stage_build_digests(self):
        service = SentimentService()
        results, errors = fan_out(lambda c: service.build_digest(c, self.as_of), self.ctx.companies, lambda c: c.symbol, self.workers)
        by_symbol = {c.symbol: c for c in self.ctx.companies}
        self.ctx.digests = {by_symbol[s].pk: d for s, d in results.items()}
        return {"ok": len(results), "errors": self._errors(errors)}

    def stage_forecast(self):
        service = ForecastService()
        jobs = [(c, h) for c in self.ctx.companies for h in self.horizons]
        results, errors = fan_out(
            lambda job: service.forecast(job[0], job[1], self.as_of),
            jobs,
            lambda job: f"{job[0].symbol}:h{job[1]}",
            self.workers,
        )
        for (company, horizon) in jobs:
            forecast = results.get(f"{company.symbol}:h{horizon}")
            if forecast is not None:
                self.ctx.forecasts[(company.pk, horizon)] = forecast
        return {"ok": len(results), "errors": self._errors(errors)}

    def stage_correlation(self):
        if len(self.ctx.companies) < 2:
            return {"skipped": "single company universe", "errors": {}}
        result, snapshot = CorrelationService().run(self.ctx.companies, self.as_of)
        self.ctx.snapshot = snapshot
        return {
            "snapshot_id": str(snapshot.pk),
            "avg_correlation": round(snapshot.avg_correlation, 4),
            "breakdown": snapshot.breakdown_flag,
            "errors": {},
        }

    def stage_fusion(self):
        service = BriefService()
        jobs = [(c, h) for c in self.ctx.companies for h in self.horizons]

        def build(job):
            company, horizon = job
            return service.generate(
                company,
                horizon,
                self.as_of,
                forecast=self.ctx.forecasts.get((company.pk, horizon)),
                digest=self.ctx.digests.get(company.pk),
                snapshot=self.ctx.snapshot,
                pipeline_run=self.run,
                actor=self.run.triggered_by,
                organization=self.run.organization,
            )

        results, errors = fan_out(build, jobs, lambda job: f"{job[0].symbol}:h{job[1]}", self.workers)
        self.ctx.briefs = list(results.values())
        return {"briefs": len(results), "errors": self._errors(errors)}
