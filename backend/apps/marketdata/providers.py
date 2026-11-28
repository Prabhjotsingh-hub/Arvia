import logging
import time
from abc import ABC, abstractmethod
from datetime import timedelta
from pathlib import Path

import pandas as pd
import requests
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

PRICE_COLUMNS = ["open", "high", "low", "close", "adj_close", "volume"]


class ProviderError(Exception):
    pass


class MarketDataProvider(ABC):
    name = "base"

    @abstractmethod
    def fetch_prices(self, symbol, start, end):
        ...

    def fetch_news(self, symbol, limit=50):
        raise ProviderError(f"{self.name} does not supply news")


class YFinanceProvider(MarketDataProvider):
    name = "yfinance"

    def fetch_prices(self, symbol, start, end):
        import yfinance as yf

        frame = yf.Ticker(symbol).history(
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),
            auto_adjust=False,
            actions=False,
        )
        if frame is None or frame.empty:
            raise ProviderError(f"yfinance returned no rows for {symbol}")
        frame = frame.rename(
            columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Adj Close": "adj_close", "Volume": "volume"}
        )
        if "adj_close" not in frame.columns:
            frame["adj_close"] = frame["close"]
        frame.index = pd.to_datetime(frame.index).tz_localize(None).normalize()
        frame.index.name = "date"
        return frame[PRICE_COLUMNS].dropna(subset=["close"])

    def fetch_news(self, symbol, limit=50):
        import yfinance as yf

        raw = yf.Ticker(symbol).news or []
        items = []
        for entry in raw[:limit]:
            content = entry.get("content") or entry
            title = content.get("title") or entry.get("title")
            if not title:
                continue
            published = content.get("pubDate") or entry.get("providerPublishTime")
            if isinstance(published, (int, float)):
                published_at = pd.Timestamp(published, unit="s", tz="UTC").to_pydatetime()
            elif published:
                published_at = pd.Timestamp(published).tz_convert("UTC").to_pydatetime()
            else:
                published_at = timezone.now()
            url = (content.get("canonicalUrl") or {}).get("url") or entry.get("link") or ""
            source = (content.get("provider") or {}).get("displayName") or entry.get("publisher") or ""
            items.append(
                {"title": title, "summary": content.get("summary") or "", "url": url, "source": source, "published_at": published_at}
            )
        return items


class NewsApiProvider(MarketDataProvider):
    name = "newsapi"

    def fetch_prices(self, symbol, start, end):
        raise ProviderError("newsapi does not supply prices")

    def fetch_news(self, symbol, limit=50):
        key = settings.ARVIA["NEWSAPI_KEY"]
        if not key:
            raise ProviderError("NEWSAPI_KEY not configured")
        query = symbol.split(".")[0]
        response = requests.get(
            "https://newsapi.org/v2/everything",
            params={"q": query, "language": "en", "sortBy": "publishedAt", "pageSize": min(limit, 100), "apiKey": key},
            timeout=15,
        )
        if response.status_code != 200:
            raise ProviderError(f"newsapi status {response.status_code}")
        items = []
        for article in response.json().get("articles", []):
            if not article.get("title"):
                continue
            items.append(
                {
                    "title": article["title"],
                    "summary": article.get("description") or "",
                    "url": article.get("url") or "",
                    "source": (article.get("source") or {}).get("name", ""),
                    "published_at": pd.Timestamp(article["publishedAt"]).tz_convert("UTC").to_pydatetime(),
                }
            )
        return items


class LocalCsvProvider(MarketDataProvider):
    name = "local_csv"

    def fetch_prices(self, symbol, start, end):
        path = Path(settings.ARVIA["DATA_DIR"]) / "prices" / f"{symbol}.csv"
        if not path.exists():
            raise ProviderError(f"no cached file for {symbol}")
        frame = pd.read_csv(path)
        frame.columns = [c.strip().lower().replace(" ", "_") for c in frame.columns]
        date_col = "date" if "date" in frame.columns else frame.columns[0]
        frame[date_col] = pd.to_datetime(frame[date_col], utc=True).dt.tz_localize(None).dt.normalize()
        frame = frame.set_index(date_col)
        frame.index.name = "date"
        if "adj_close" not in frame.columns:
            frame["adj_close"] = frame["close"]
        frame = frame.loc[(frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))]
        if frame.empty:
            raise ProviderError(f"cached file for {symbol} has no rows in range")
        return frame[PRICE_COLUMNS].dropna(subset=["close"])


class ProviderChain:
    def __init__(self, price_providers=None, news_providers=None, attempts=2, backoff=1.5):
        self.price_providers = price_providers or [YFinanceProvider(), LocalCsvProvider()]
        self.news_providers = news_providers or [YFinanceProvider(), NewsApiProvider()]
        self.attempts = attempts
        self.backoff = backoff

    def _try(self, providers, method, *args, **kwargs):
        errors = []
        for provider in providers:
            for attempt in range(self.attempts):
                try:
                    return getattr(provider, method)(*args, **kwargs), provider.name
                except ProviderError as exc:
                    errors.append(f"{provider.name}: {exc}")
                    break
                except Exception as exc:
                    errors.append(f"{provider.name}: {exc}")
                    time.sleep(self.backoff * (attempt + 1))
        raise ProviderError("; ".join(errors) or "no providers configured")

    def fetch_prices(self, symbol, start, end):
        return self._try(self.price_providers, "fetch_prices", symbol, start, end)

    def fetch_news(self, symbol, limit=50):
        return self._try(self.news_providers, "fetch_news", symbol, limit)
