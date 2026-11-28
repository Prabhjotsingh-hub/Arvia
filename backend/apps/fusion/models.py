from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class CalibrationProfile(BaseModel):
    name = models.CharField(max_length=120)
    bins = models.JSONField(default=list)
    metrics = models.JSONField(default=dict, blank=True)
    source_backtest = models.ForeignKey(
        "backtesting.BacktestRun", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    is_active = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-created_at"]


class ResearchBrief(BaseModel):
    class Label(models.TextChoices):
        BULLISH = "BULLISH", "Bullish"
        BEARISH = "BEARISH", "Bearish"
        NEUTRAL = "NEUTRAL", "Neutral"

    class Band(models.TextChoices):
        HIGH = "HIGH", "High"
        MEDIUM = "MEDIUM", "Medium"
        LOW = "LOW", "Low"

    class ReviewStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        FLAGGED = "flagged", "Flagged"

    company = models.ForeignKey("marketdata.Company", on_delete=models.CASCADE, related_name="briefs")
    as_of_date = models.DateField(db_index=True)
    horizon = models.PositiveIntegerField()
    version = models.PositiveIntegerField(default=1)
    is_current = models.BooleanField(default=True, db_index=True)
    direction = models.SmallIntegerField()
    direction_label = models.CharField(max_length=8, choices=Label.choices, db_index=True)
    view_score = models.FloatField()
    confidence = models.FloatField(db_index=True)
    raw_confidence = models.FloatField()
    confidence_band = models.CharField(max_length=8, choices=Band.choices, db_index=True)
    reasoning = models.JSONField(default=list)
    risks = models.JSONField(default=list)
    mitigations = models.JSONField(default=list)
    components = models.JSONField(default=dict)
    staleness = models.JSONField(default=dict)
    data_versions = models.JSONField(default=dict)
    disclosure = models.TextField()
    content_hash = models.CharField(max_length=64, db_index=True)
    max_risk_severity = models.PositiveSmallIntegerField(default=0)
    forecast = models.ForeignKey("forecasting.Forecast", null=True, on_delete=models.SET_NULL, related_name="briefs")
    digest = models.ForeignKey("sentiment.SentimentDigest", null=True, on_delete=models.SET_NULL, related_name="briefs")
    snapshot = models.ForeignKey("correlation.CorrelationSnapshot", null=True, on_delete=models.SET_NULL, related_name="briefs")
    pipeline_run = models.ForeignKey("pipeline.PipelineRun", null=True, on_delete=models.SET_NULL, related_name="briefs")
    review_status = models.CharField(max_length=12, choices=ReviewStatus.choices, default=ReviewStatus.PENDING, db_index=True)

    class Meta:
        ordering = ["-as_of_date", "-confidence"]
        constraints = [
            models.UniqueConstraint(fields=["company", "as_of_date", "horizon", "version"], name="uniq_brief_version")
        ]
        indexes = [models.Index(fields=["company", "horizon", "-as_of_date", "is_current"])]


class AnalystReview(BaseModel):
    class Decision(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        FLAGGED = "flagged", "Flagged"

    brief = models.ForeignKey(ResearchBrief, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="brief_reviews")
    organization = models.ForeignKey("accounts.Organization", on_delete=models.CASCADE, related_name="brief_reviews")
    decision = models.CharField(max_length=12, choices=Decision.choices)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
