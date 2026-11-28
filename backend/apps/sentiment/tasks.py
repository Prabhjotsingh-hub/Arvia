from datetime import date

from celery import shared_task
from django.utils import timezone

from apps.marketdata.models import Company
from apps.sentiment.services import SentimentService


@shared_task
def score_pending_news_task(limit=500):
    result = SentimentService().score_pending(limit=limit)
    return {"scored": result["scored"], "model": result["model"]}


@shared_task
def build_digest_task(company_id, as_of=None):
    company = Company.objects.get(pk=company_id)
    day = date.fromisoformat(as_of) if as_of else timezone.localdate()
    digest = SentimentService().build_digest(company, day)
    return {"digest_id": str(digest.pk), "n_items": digest.n_items}
