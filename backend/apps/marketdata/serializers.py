from rest_framework import serializers

from apps.core.exceptions import DomainError
from apps.marketdata.models import Company, NewsItem, PriceBar, Watchlist


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "symbol", "exchange", "name", "sector", "industry", "currency", "is_pilot"]


class PriceBarSerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceBar
        fields = ["date", "open", "high", "low", "close", "adj_close", "volume", "source"]


class NewsItemSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="company.symbol", read_only=True)
    sentiment = serializers.SerializerMethodField()

    class Meta:
        model = NewsItem
        fields = ["id", "symbol", "title", "summary", "url", "source", "published_at", "sentiment"]

    def get_sentiment(self, obj):
        score = getattr(obj, "sentiment", None)
        if score is None:
            return None
        return {"label": score.label, "score": score.score, "confidence": score.confidence}


class WatchlistSerializer(serializers.ModelSerializer):
    company_detail = CompanySerializer(source="company", read_only=True)

    class Meta:
        model = Watchlist
        fields = ["id", "company", "company_detail", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_company(self, company):
        org = self.context["request"].user.organization
        if Watchlist.objects.filter(organization=org, company=company).exists():
            raise serializers.ValidationError("Company already on the watchlist.")
        from django.conf import settings

        if Watchlist.objects.filter(organization=org).count() >= settings.ARVIA["MAX_UNIVERSE"]:
            raise DomainError(f"Watchlist is limited to {settings.ARVIA['MAX_UNIVERSE']} companies in the pilot universe.")
        return company
