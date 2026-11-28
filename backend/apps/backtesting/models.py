from django.conf import settings
from django.db import models, transaction

from apps.core.models import BaseModel


class TrialCounter(models.Model):
    name = models.CharField(max_length=64, unique=True, default="global")
    count = models.PositiveIntegerField(default=0)

    @classmethod
    def next(cls, name="global"):
        with transaction.atomic():
            counter, _ = cls.objects.select_for_update().get_or_create(name=name)
            counter.count += 1
            counter.save(update_fields=["count"])
            return counter.count


class BacktestRun(BaseModel):
    class Mode(models.TextChoices):
        FUSED = "fused", "Fused"
        SENTIMENT_ONLY = "sentiment_only", "Sentiment only"
        PRICE_ONLY = "price_only", "Price only"
        CORRELATION_ONLY = "correlation_only", "Correlation only"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"

    organization = models.ForeignKey("accounts.Organization", null=True, blank=True, on_delete=models.SET_NULL, related_name="backtests")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    group_id = models.UUIDField(null=True, blank=True, db_index=True)
    name = models.CharField(max_length=160)
    mode = models.CharField(max_length=20, choices=Mode.choices, default=Mode.FUSED)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    config = models.JSONField(default=dict)
    symbols = models.JSONField(default=list)
    trial_number = models.PositiveIntegerField(default=1)
    metrics = models.JSONField(default=dict, blank=True)
    equity_curve = models.JSONField(default=list, blank=True)
    calibration = models.JSONField(default=dict, blank=True)
    trades_summary = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
