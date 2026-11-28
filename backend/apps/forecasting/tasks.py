from datetime import date

from celery import shared_task
from django.utils import timezone

from apps.forecasting.services import ForecastService
from apps.marketdata.models import Company


@shared_task
def forecast_company_task(company_id, horizon=None, as_of=None):
    company = Company.objects.get(pk=company_id)
    day = date.fromisoformat(as_of) if as_of else timezone.localdate()
    forecast = ForecastService().forecast(company, horizon, day)
    return {"forecast_id": str(forecast.pk), "label": forecast.label, "agreement": forecast.agreement}
