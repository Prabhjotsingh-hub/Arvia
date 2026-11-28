from rest_framework import serializers

from apps.pipeline.models import PipelineRun, PipelineStageRun


class StageSerializer(serializers.ModelSerializer):
    class Meta:
        model = PipelineStageRun
        fields = ["name", "order", "status", "started_at", "finished_at", "duration_ms", "detail", "error"]


class PipelineRunSerializer(serializers.ModelSerializer):
    stages = StageSerializer(many=True, read_only=True)

    class Meta:
        model = PipelineRun
        fields = [
            "id", "trigger", "status", "params", "summary", "latency_ms", "within_budget",
            "started_at", "finished_at", "error", "stages", "created_at",
        ]


class PipelineRunListSerializer(PipelineRunSerializer):
    class Meta(PipelineRunSerializer.Meta):
        fields = [f for f in PipelineRunSerializer.Meta.fields if f != "stages"]


class PipelineTriggerSerializer(serializers.Serializer):
    symbols = serializers.ListField(child=serializers.CharField(), required=False)
    horizons = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=250), required=False)
    stages = serializers.ListField(child=serializers.CharField(), required=False)
    as_of = serializers.DateField(required=False)
    wait = serializers.BooleanField(required=False, default=False)

    def validate_stages(self, value):
        from apps.pipeline.orchestrator import ALL_STAGES

        unknown = [s for s in value if s not in ALL_STAGES]
        if unknown:
            raise serializers.ValidationError(f"Unknown stages: {unknown}. Valid: {list(ALL_STAGES)}")
        return value
