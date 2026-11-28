from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from apps.accounts.models import Organization
from apps.assistant.models import Message


@shared_task
def enforce_retention_task():
    removed = 0
    for organization in Organization.objects.filter(is_active=True):
        cutoff = timezone.now() - timedelta(days=organization.data_retention_days)
        deleted, _ = Message.objects.filter(conversation__organization=organization, created_at__lt=cutoff).delete()
        removed += deleted
    return {"removed": removed}
