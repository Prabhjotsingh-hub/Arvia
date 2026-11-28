from rest_framework import serializers

from apps.fusion.models import AnalystReview, ResearchBrief


class AnalystReviewSerializer(serializers.ModelSerializer):
    reviewer_email = serializers.CharField(source="reviewer.email", read_only=True)

    class Meta:
        model = AnalystReview
        fields = ["id", "decision", "notes", "reviewer_email", "created_at"]
        read_only_fields = ["id", "reviewer_email", "created_at"]


class BriefListSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="company.symbol", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    sector = serializers.CharField(source="company.sector", read_only=True)
    top_risks = serializers.SerializerMethodField()

    class Meta:
        model = ResearchBrief
        fields = [
            "id", "symbol", "company_name", "sector", "as_of_date", "horizon", "version", "direction_label",
            "view_score", "confidence", "confidence_band", "max_risk_severity", "top_risks", "review_status",
            "created_at",
        ]

    def get_top_risks(self, obj):
        return [{"code": r["code"], "severity": r["severity"]} for r in obj.risks[:3]]


class BriefSerializer(BriefListSerializer):
    reviews = AnalystReviewSerializer(many=True, read_only=True)

    class Meta(BriefListSerializer.Meta):
        fields = BriefListSerializer.Meta.fields + [
            "reasoning", "risks", "mitigations", "components", "staleness", "data_versions",
            "raw_confidence", "disclosure", "content_hash", "is_current", "reviews",
        ]


class ReviewCreateSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=AnalystReview.Decision.choices)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=4000)


class GenerateSerializer(serializers.Serializer):
    symbol = serializers.CharField()
    horizon = serializers.IntegerField(required=False, min_value=1, max_value=250)
    refresh = serializers.BooleanField(required=False, default=False)
