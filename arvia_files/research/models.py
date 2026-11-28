from django.conf import settings
from django.db import models


class ResearchBrief(models.Model):

    VIEW_POSITIVE, VIEW_NEGATIVE, VIEW_NEUTRAL = "positive", "negative", "neutral"
    VIEWS = [(VIEW_POSITIVE, "Positive bias"), (VIEW_NEGATIVE, "Negative bias"),
             (VIEW_NEUTRAL, "Neutral / no statistical edge")]
    STATUS = [("draft", "Draft — awaiting analyst review"), ("approved", "Reviewed & approved"),
              ("rejected", "Rejected by analyst")]

    organization = models.ForeignKey("core.Organization", on_delete=models.PROTECT, related_name="briefs")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                   related_name="briefs_created")
    created_at = models.DateTimeField(auto_now_add=True)

    symbol = models.CharField(max_length=32, db_index=True)
    company = models.CharField(max_length=200, blank=True)
    sector = models.CharField(max_length=64, blank=True)
    horizon = models.PositiveSmallIntegerField()
    as_of = models.DateField()
    last_close = models.FloatField()

    view = models.CharField(max_length=10, choices=VIEWS)
    probability_up = models.FloatField()
    confidence = models.FloatField(help_text="Calibrated probability of the stated direction, %")
    model_agreement = models.FloatField(help_text="% of models agreeing with the ensemble direction")
    high_conviction = models.BooleanField(default=False)
    expected_return = models.FloatField(help_text="% over horizon")
    expected_volatility = models.FloatField(help_text="% over horizon")
    reference_price = models.FloatField(help_text="Model central estimate for close at horizon")
    range_low = models.FloatField()
    range_high = models.FloatField()

    summary = models.TextField()
    reasoning = models.JSONField(default=list)
    risks = models.JSONField(default=list)
    mitigations = models.JSONField(default=list)
    signals = models.JSONField(default=dict, help_text="Per-module scores fed into the fusion engine")
    model_outputs = models.JSONField(default=dict)
    model_version = models.CharField(max_length=64, blank=True)
    disclosure = models.TextField()

    status = models.CharField(max_length=10, choices=STATUS, default="draft")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="briefs_reviewed")
    review_note = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.symbol} {self.horizon}d {self.get_view_display()} ({self.as_of})"
