from rest_framework import serializers

from apps.backtesting.models import BacktestRun


class BacktestListSerializer(serializers.ModelSerializer):
    summary = serializers.SerializerMethodField()

    class Meta:
        model = BacktestRun
        fields = ["id", "name", "mode", "status", "group_id", "trial_number", "symbols", "summary", "created_at", "finished_at"]

    def get_summary(self, obj):
        keys = ("total_return", "sharpe", "max_drawdown", "dsr", "directional_accuracy", "ece")
        return {k: obj.metrics.get(k) for k in keys if k in obj.metrics}


class BacktestSerializer(BacktestListSerializer):
    class Meta(BacktestListSerializer.Meta):
        fields = BacktestListSerializer.Meta.fields + [
            "config", "metrics", "equity_curve", "calibration", "trades_summary", "error", "started_at",
        ]


class BacktestCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    symbols = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    mode = serializers.ChoiceField(choices=BacktestRun.Mode.choices, default=BacktestRun.Mode.FUSED)
    horizon = serializers.IntegerField(required=False, default=5, min_value=1, max_value=60)
    top_k = serializers.IntegerField(required=False, default=3, min_value=1, max_value=10)
    rebalance_every = serializers.IntegerField(required=False, min_value=1, max_value=60)
    weighting = serializers.ChoiceField(choices=["equal", "inverse_vol", "hrp"], required=False, default="equal")
    long_only = serializers.BooleanField(required=False, default=True)
    initial_capital = serializers.FloatField(required=False, default=1_000_000, min_value=1000)

    def validate(self, attrs):
        if attrs["end_date"] <= attrs["start_date"]:
            raise serializers.ValidationError("end_date must be after start_date.")
        return attrs

    def config(self):
        data = self.validated_data
        return {
            "start_date": data["start_date"].isoformat(),
            "end_date": data["end_date"].isoformat(),
            "horizon": data["horizon"],
            "top_k": data["top_k"],
            "rebalance_every": data.get("rebalance_every") or data["horizon"],
            "weighting": data["weighting"],
            "long_only": data["long_only"],
            "initial_capital": data["initial_capital"],
        }
