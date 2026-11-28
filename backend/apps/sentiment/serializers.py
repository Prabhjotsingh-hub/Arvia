from rest_framework import serializers

from apps.sentiment.models import SentimentDigest


class DigestSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="company.symbol", read_only=True)

    class Meta:
        model = SentimentDigest
        fields = [
            "id", "symbol", "date", "n_items", "mean_score", "weighted_score", "positive_share",
            "negative_share", "flip_rate", "lookback_days", "top_news", "updated_at",
        ]


class AnalyzeSerializer(serializers.Serializer):
    texts = serializers.ListField(child=serializers.CharField(max_length=2000), min_length=1, max_length=20)
