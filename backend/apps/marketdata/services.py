import hashlib
import logging
import math
from datetime import timedelta

import numpy as np
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.marketdata.models import Company, DataFeedStatus, NewsItem, PriceBar
from apps.marketdata.providers import ProviderChain, ProviderError

logger = logging.getLogger(__name__)


class FeedStatusService:
    @staticmethod
    def success(company, kind, provider):
        now = timezone.now()
        DataFeedStatus.objects.update_or_create(
            company=company,
            kind=kind,
            defaults={
                "last_attempt_at": now,
                "last_success_at": now,
                "last_provider": provider,
                "last_error": "",
                "consecutive_failures": 0,
            },
        )

    @staticmethod
    def failure(company, kind, error):
        status, _ = DataFeedStatus.objects.get_or_create(company=company, kind=kind)
        status.last_attempt_at = timezone.now()
        status.last_error = str(error)[:2000]
        status.consecutive_failures += 1
        status.save()


class IngestionService:
    def __init__(self, chain=None):
        self.chain = chain or ProviderChain()

    def ingest_prices(self, company, lookback_days=None):
        today = timezone.localdate()
        last = company.bars.order_by("-date").values_list("date", flat=True).first()
        if lookback_days:
            start = today - timedelta(days=lookback_days)
        elif last:
            start = last - timedelta(days=7)
        else:
            start = today - timedelta(days=settings.ARVIA["PRICE_HISTORY_DAYS"])
        try:
            frame, provider = self.chain.fetch_prices(company.symbol, start, today)
        except ProviderError as exc:
            FeedStatusService.failure(company, DataFeedStatus.Kind.PRICES, exc)
            raise
        rows = []
        for ts, row in frame.iterrows():
            volume = row["volume"]
            rows.append(
                PriceBar(
                    company=company,
                    date=ts.date(),
                    open=float(row["open"]),
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    adj_close=float(row["adj_close"]) if not math.isnan(row["adj_close"]) else float(row["close"]),
                    volume=int(volume) if volume == volume else 0,
                    source=provider,
                )
            )
        with transaction.atomic():
            PriceBar.objects.bulk_create(
                rows,
                batch_size=1000,
                update_conflicts=True,
                unique_fields=["company", "date"],
                update_fields=["open", "high", "low", "close", "adj_close", "volume", "source"],
            )
        FeedStatusService.success(company, DataFeedStatus.Kind.PRICES, provider)
        return {"symbol": company.symbol, "rows": len(rows), "provider": provider, "last_date": frame.index.max().date().isoformat()}

    def ingest_news(self, company, limit=50):
        try:
            items, provider = self.chain.fetch_news(company.symbol, limit)
        except ProviderError as exc:
            FeedStatusService.failure(company, DataFeedStatus.Kind.NEWS, exc)
            raise
        prepared = {}
        for item in items:
            basis = item["url"] or f"{item['title']}|{item['published_at'].isoformat()}"
            digest = hashlib.sha256(f"{company.pk}|{basis}".encode()).hexdigest()
            prepared[digest] = item
        existing = set(NewsItem.objects.filter(content_hash__in=list(prepared)).values_list("content_hash", flat=True))
        fresh = [
            NewsItem(
                company=company,
                title=item["title"][:1000],
                summary=item["summary"],
                url=item["url"],
                source=item["source"],
                provider=provider,
                published_at=item["published_at"],
                content_hash=digest,
            )
            for digest, item in prepared.items()
            if digest not in existing
        ]
        NewsItem.objects.bulk_create(fresh, batch_size=200, ignore_conflicts=True)
        FeedStatusService.success(company, DataFeedStatus.Kind.NEWS, provider)
        return {
            "symbol": company.symbol,
            "fetched": len(prepared),
            "new": len(fresh),
            "provider": provider,
            "new_ids": [n.pk for n in fresh],
        }


class StalenessService:
    @staticmethod
    def report(company):
        cfg = settings.ARVIA
        today = timezone.localdate()
        last_bar = company.bars.order_by("-date").values_list("date", flat=True).first()
        last_news = company.news.order_by("-published_at").values_list("published_at", flat=True).first()
        price_age_bdays = None
        price_stale = True
        if last_bar:
            price_age_bdays = int(np.busday_count(last_bar, today))
            price_stale = price_age_bdays > cfg["STALE_PRICE_BDAYS"]
        news_age_hours = None
        news_stale = True
        if last_news:
            news_age_hours = round((timezone.now() - last_news).total_seconds() / 3600, 1)
            news_stale = news_age_hours > cfg["STALE_NEWS_HOURS"]
        failures = {
            s.kind: s.consecutive_failures for s in company.feed_status.all()
        }
        return {
            "price_last_date": last_bar.isoformat() if last_bar else None,
            "price_age_bdays": price_age_bdays,
            "price_stale": price_stale,
            "news_last_published": last_news.isoformat() if last_news else None,
            "news_age_hours": news_age_hours,
            "news_stale": news_stale,
            "feed_failures": failures,
        }
