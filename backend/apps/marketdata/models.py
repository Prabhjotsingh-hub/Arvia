from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class Company(BaseModel):
    class Exchange(models.TextChoices):
        NSE = "NSE", "NSE"
        BSE = "BSE", "BSE"
        NASDAQ = "NASDAQ", "NASDAQ"
        NYSE = "NYSE", "NYSE"

    symbol = models.CharField(max_length=32)
    exchange = models.CharField(max_length=8, choices=Exchange.choices, default=Exchange.NSE)
    name = models.CharField(max_length=160)
    sector = models.CharField(max_length=80, db_index=True)
    industry = models.CharField(max_length=120, blank=True)
    currency = models.CharField(max_length=8, default="INR")
    is_pilot = models.BooleanField(default=False, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    meta = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["symbol"]
        verbose_name_plural = "companies"
        constraints = [models.UniqueConstraint(fields=["symbol", "exchange"], name="uniq_company_symbol_exchange")]

    def __str__(self):
        return self.symbol

    @property
    def market(self):
        return "NSE" if self.exchange in {"NSE", "BSE"} else "US"


class PriceBar(models.Model):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="bars")
    date = models.DateField()
    open = models.FloatField()
    high = models.FloatField()
    low = models.FloatField()
    close = models.FloatField()
    adj_close = models.FloatField()
    volume = models.BigIntegerField(default=0)
    source = models.CharField(max_length=32, blank=True)

    class Meta:
        ordering = ["company", "date"]
        constraints = [models.UniqueConstraint(fields=["company", "date"], name="uniq_bar_company_date")]
        indexes = [models.Index(fields=["company", "-date"])]


class NewsItem(BaseModel):
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="news")
    title = models.TextField()
    summary = models.TextField(blank=True)
    url = models.TextField(blank=True)
    source = models.CharField(max_length=120, blank=True)
    provider = models.CharField(max_length=32, blank=True)
    published_at = models.DateTimeField(db_index=True)
    content_hash = models.CharField(max_length=64, unique=True)

    class Meta:
        ordering = ["-published_at"]
        indexes = [models.Index(fields=["company", "-published_at"])]


class Watchlist(BaseModel):
    organization = models.ForeignKey("accounts.Organization", on_delete=models.CASCADE, related_name="watchlist")
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="watchers")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "company"], name="uniq_watchlist_entry")]


class DataFeedStatus(BaseModel):
    class Kind(models.TextChoices):
        PRICES = "prices", "Prices"
        NEWS = "news", "News"

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="feed_status")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_provider = models.CharField(max_length=32, blank=True)
    last_error = models.TextField(blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "kind"], name="uniq_feed_status")]
