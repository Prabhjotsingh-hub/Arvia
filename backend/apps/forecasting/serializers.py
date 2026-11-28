import os

from rest_framework import serializers

from apps.forecasting.models import Forecast, ModelPrediction, ModelVersion
from apps.forecasting.services import ForecastService


class ModelPredictionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelPrediction
        fields = [
            "model_label", "prob_up", "prob_hold", "prob_down", "expected_return",
            "volatility", "price_target", "weight", "latency_ms",
        ]


class ForecastSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="company.symbol", read_only=True)
    predictions = ModelPredictionSerializer(many=True, read_only=True)

    class Meta:
        model = Forecast
        fields = [
            "id", "symbol", "as_of", "horizon", "direction", "label", "prob_up", "prob_hold", "prob_down",
            "expected_return", "volatility", "price_target", "last_close", "agreement", "n_models", "regime",
            "regime_score", "latency_ms", "last_bar_date", "predictions",
        ]


class ForecastListSerializer(ForecastSerializer):
    class Meta(ForecastSerializer.Meta):
        fields = [f for f in ForecastSerializer.Meta.fields if f != "predictions"]


class ModelVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelVersion
        fields = [
            "id", "name", "version_tag", "family", "runtime", "market", "horizon", "artifact_path",
            "artifact_sha256", "config", "metrics", "weight", "is_active", "trained_at", "notes",
        ]
        read_only_fields = ["id", "artifact_sha256"]

    def validate(self, attrs):
        runtime = attrs.get("runtime", getattr(self.instance, "runtime", "torch"))
        path = attrs.get("artifact_path", getattr(self.instance, "artifact_path", ""))
        if runtime != "baseline":
            if not path or not os.path.exists(path):
                raise serializers.ValidationError({"artifact_path": "Artifact file not found on the server."})
        return attrs

    def create(self, validated_data):
        path = validated_data.get("artifact_path")
        if path and os.path.exists(path):
            validated_data["artifact_sha256"] = ForecastService.sha256_of(path)
        return super().create(validated_data)


class RunForecastSerializer(serializers.Serializer):
    symbol = serializers.CharField()
    horizon = serializers.IntegerField(required=False, min_value=1, max_value=250)
    as_of = serializers.DateField(required=False)
    persist = serializers.BooleanField(required=False, default=True)
