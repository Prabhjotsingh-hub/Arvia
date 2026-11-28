from django.db import models

from apps.core.models import BaseModel


class SentimentScore(BaseModel):
    news = models.OneToOneField("marketdata.NewsItem", on_delete=models.CASCADE, related_name="sentiment")
    model_name = models.CharField(max_length=80)
    label = models.CharField(max_length=12, db_index=True)
    positive = models.FloatField()
    neutral = models.FloatField()
    negative = models.FloatField()
    score = models.FloatField()
    confidence = models.FloatField()
    inference_ms = models.FloatField(default=0.0)


class SentimentDigest(BaseModel):
    company = models.ForeignKey("marketdata.Company", on_delete=models.CASCADE, related_name="digests")
    date = models.DateField(db_index=True)
    n_items = models.PositiveIntegerField(default=0)
    mean_score = models.FloatField(default=0.0)
    weighted_score = models.FloatField(default=0.0)
    positive_share = models.FloatField(default=0.0)
    negative_share = models.FloatField(default=0.0)
    flip_rate = models.FloatField(default=0.0)
    lookback_days = models.PositiveIntegerField(default=3)
    top_news = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["company", "date"], name="uniq_digest_company_date")]
