from celery import shared_task

from apps.marketdata.models import Company
from apps.marketdata.providers import ProviderError
from apps.marketdata.services import IngestionService


@shared_task(bind=True, autoretry_for=(ProviderError,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def ingest_prices_task(self, company_id, lookback_days=None):
    company = Company.objects.get(pk=company_id)
    return IngestionService().ingest_prices(company, lookback_days)


@shared_task(bind=True, autoretry_for=(ProviderError,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def ingest_news_task(self, company_id):
    company = Company.objects.get(pk=company_id)
    result = IngestionService().ingest_news(company)
    result.pop("new_ids", None)
    return result


@shared_task
def ingest_universe_task(kind="prices"):
    ids = list(Company.objects.filter(is_active=True, is_pilot=True).values_list("pk", flat=True))
    task = ingest_prices_task if kind == "prices" else ingest_news_task
    for company_id in ids:
        task.delay(str(company_id))
    return {"queued": len(ids), "kind": kind}
