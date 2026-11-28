import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.marketdata.models import Company, NewsItem
from apps.marketdata.services import IngestionService
from apps.pipeline.models import PipelineRun
from apps.pipeline.orchestrator import PipelineOrchestrator
from apps.sentiment.services import SentimentService

logger = logging.getLogger(__name__)

PROFILES = {
    "premarket": ["ingest_news", "score_sentiment", "build_digests", "forecast", "correlation", "fusion"],
    "close": None,
    "event": ["build_digests", "forecast", "correlation", "fusion"],
}


@shared_task(bind=True)
def run_pipeline_task(self, run_id):
    run = PipelineRun.objects.get(pk=run_id)
    run.celery_task_id = self.request.id or ""
    run.save(update_fields=["celery_task_id", "updated_at"])
    PipelineOrchestrator(run).execute()
    return {"run_id": str(run.pk), "status": run.status, "latency_ms": run.latency_ms}


@shared_task
def scheduled_pipeline_task(profile="close"):
    run = PipelineRun.objects.create(
        trigger=PipelineRun.Trigger.SCHEDULE,
        params={"profile": profile, "stages": PROFILES.get(profile)},
    )
    return run_pipeline_task.delay(str(run.pk)).id


@shared_task
def poll_news_events_task():
    companies = list(Company.objects.filter(is_active=True, is_pilot=True))
    service = IngestionService()
    for company in companies:
        try:
            service.ingest_news(company)
        except Exception as exc:
            logger.warning("news poll failed for %s: %s", company.symbol, exc)
    result = SentimentService().score_pending(limit=500)
    by_company = {}
    for event in result["events"]:
        previous = by_company.get(event["company_id"])
        if previous is None or event["published_at"] < previous["published_at"]:
            by_company[event["company_id"]] = event
    cutoff = timezone.now() - timedelta(minutes=30)
    triggered = []
    for company_id, event in by_company.items():
        recent = PipelineRun.objects.filter(
            trigger=PipelineRun.Trigger.EVENT, params__symbols__contains=[company_id], created_at__gte=cutoff
        ).exists()
        if recent:
            continue
        company = Company.objects.get(pk=company_id)
        run = PipelineRun.objects.create(
            trigger=PipelineRun.Trigger.EVENT,
            params={
                "symbols": [company.symbol],
                "stages": PROFILES["event"],
                "event_published_at": event["published_at"],
                "event_news_id": event["news_id"],
            },
        )
        run_pipeline_task.delay(str(run.pk))
        triggered.append(company.symbol)
    return {"scored": result["scored"], "triggered": triggered}
