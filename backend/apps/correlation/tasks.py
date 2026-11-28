from datetime import date

from celery import shared_task
from django.utils import timezone

from apps.correlation.services import CorrelationService
from apps.marketdata.models import Company


@shared_task
def build_correlation_task(symbols=None, as_of=None):
    day = date.fromisoformat(as_of) if as_of else timezone.localdate()
    queryset = Company.objects.filter(is_active=True)
    queryset = queryset.filter(symbol__in=symbols) if symbols else queryset.filter(is_pilot=True)
    companies = list(queryset)
    _, snapshot = CorrelationService().run(companies, day)
    return {"snapshot_id": str(snapshot.pk), "avg_correlation": snapshot.avg_correlation}
