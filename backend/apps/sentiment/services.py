import time
from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.db import transaction

from apps.core.utils import end_of_day
from apps.marketdata.models import NewsItem
from apps.sentiment.engine import get_engine
from apps.sentiment.models import SentimentDigest, SentimentScore


@dataclass
class DigestResult:
    company_id: object
    date: object
    n_items: int = 0
    mean_score: float = 0.0
    weighted_score: float = 0.0
    positive_share: float = 0.0
    negative_share: float = 0.0
    flip_rate: float = 0.0
    lookback_days: int = 3
    top_news: list = field(default_factory=list)


class SentimentService:
    def score_pending(self, limit=500, company=None):
        queryset = NewsItem.objects.filter(sentiment__isnull=True).order_by("-published_at")
        if company is not None:
            queryset = queryset.filter(company=company)
        items = list(queryset[:limit])
        if not items:
            return {"scored": 0, "model": None, "events": []}
        engine = get_engine()
        texts = [f"{i.title}. {i.summary}"[:1500] if i.summary else i.title for i in items]
        started = time.perf_counter()
        results = engine.score_batch(texts)
        per_item_ms = (time.perf_counter() - started) * 1000 / len(items)
        cfg = settings.ARVIA
        rows = []
        events = []
        for item, result in zip(items, results):
            score = result.positive - result.negative
            confidence = max(result.positive, result.neutral, result.negative)
            rows.append(
                SentimentScore(
                    news=item,
                    model_name=engine.name,
                    label=result.label,
                    positive=result.positive,
                    neutral=result.neutral,
                    negative=result.negative,
                    score=score,
                    confidence=confidence,
                    inference_ms=per_item_ms,
                )
            )
            if abs(score) >= cfg["EVENT_SCORE_THRESHOLD"] and confidence >= cfg["EVENT_CONFIDENCE_THRESHOLD"]:
                events.append(
                    {"company_id": str(item.company_id), "news_id": str(item.pk), "published_at": item.published_at.isoformat(), "score": score}
                )
        with transaction.atomic():
            SentimentScore.objects.bulk_create(rows, batch_size=200, ignore_conflicts=True)
        return {"scored": len(rows), "model": engine.name, "events": events, "per_item_ms": round(per_item_ms, 2)}

    def compute_digest(self, company, as_of, lookback_days=None, halflife_hours=None):
        cfg = settings.ARVIA
        lookback_days = lookback_days or cfg["DIGEST_LOOKBACK_DAYS"]
        halflife = halflife_hours or cfg["DIGEST_HALFLIFE_HOURS"]
        end = end_of_day(as_of)
        start = end - timedelta(days=lookback_days)
        scores = list(
            SentimentScore.objects.filter(news__company=company, news__published_at__gte=start, news__published_at__lte=end)
            .select_related("news")
            .order_by("news__published_at")
        )
        result = DigestResult(company_id=company.pk, date=as_of, lookback_days=lookback_days)
        if not scores:
            return result
        weights, values = [], []
        for s in scores:
            age_hours = (end - s.news.published_at).total_seconds() / 3600
            weights.append((0.5 ** (age_hours / halflife)) * s.confidence)
            values.append(s.score)
        total_weight = sum(weights) or 1.0
        result.n_items = len(scores)
        result.mean_score = sum(values) / len(values)
        result.weighted_score = sum(w * v for w, v in zip(weights, values)) / total_weight
        result.positive_share = sum(s.label == "positive" for s in scores) / len(scores)
        result.negative_share = sum(s.label == "negative" for s in scores) / len(scores)
        signs = [1 if v > 0.1 else -1 if v < -0.1 else 0 for v in values]
        active = [s for s in signs if s != 0]
        flips = sum(1 for a, b in zip(active, active[1:]) if a != b)
        result.flip_rate = flips / max(len(active) - 1, 1) if len(active) > 1 else 0.0
        ranked = sorted(scores, key=lambda s: abs(s.score) * s.confidence, reverse=True)[:5]
        result.top_news = [
            {
                "title": s.news.title,
                "url": s.news.url,
                "label": s.label,
                "score": round(s.score, 4),
                "published_at": s.news.published_at.isoformat(),
            }
            for s in ranked
        ]
        return result

    def build_digest(self, company, as_of, **kwargs):
        result = self.compute_digest(company, as_of, **kwargs)
        digest, _ = SentimentDigest.objects.update_or_create(
            company=company,
            date=as_of,
            defaults={
                "n_items": result.n_items,
                "mean_score": result.mean_score,
                "weighted_score": result.weighted_score,
                "positive_share": result.positive_share,
                "negative_share": result.negative_share,
                "flip_rate": result.flip_rate,
                "lookback_days": result.lookback_days,
                "top_news": result.top_news,
            },
        )
        return digest
