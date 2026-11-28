from rest_framework import serializers

from apps.correlation.models import CorrelationSnapshot, PeerCorrelation


class PeerSerializer(serializers.ModelSerializer):
    symbol = serializers.CharField(source="company.symbol", read_only=True)
    peer_symbol = serializers.CharField(source="peer.symbol", read_only=True)

    class Meta:
        model = PeerCorrelation
        fields = ["symbol", "peer_symbol", "correlation", "rank", "same_sector"]


class SnapshotListSerializer(serializers.ModelSerializer):
    class Meta:
        model = CorrelationSnapshot
        fields = ["id", "as_of", "window", "method", "symbols", "avg_correlation", "breakdown_flag", "shrinkage"]


class SnapshotSerializer(SnapshotListSerializer):
    peers = PeerSerializer(many=True, read_only=True)

    class Meta(SnapshotListSerializer.Meta):
        fields = SnapshotListSerializer.Meta.fields + ["matrix", "sector_matrix", "peers"]


class BuildSerializer(serializers.Serializer):
    symbols = serializers.ListField(child=serializers.CharField(), required=False)
    window = serializers.IntegerField(required=False, min_value=20, max_value=500)
    method = serializers.ChoiceField(choices=["pearson", "spearman", "kendall"], required=False, default="pearson")
    as_of = serializers.DateField(required=False)
