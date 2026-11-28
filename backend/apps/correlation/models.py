from django.db import models

from apps.core.models import BaseModel


class CorrelationSnapshot(BaseModel):
    as_of = models.DateField(db_index=True)
    window = models.PositiveIntegerField()
    method = models.CharField(max_length=16, default="pearson")
    universe_hash = models.CharField(max_length=64, db_index=True)
    symbols = models.JSONField(default=list)
    matrix = models.JSONField(default=dict)
    sector_matrix = models.JSONField(default=dict)
    avg_correlation = models.FloatField(default=0.0)
    breakdown_flag = models.BooleanField(default=False)
    shrinkage = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["-as_of"]
        constraints = [
            models.UniqueConstraint(fields=["as_of", "window", "method", "universe_hash"], name="uniq_corr_snapshot")
        ]


class PeerCorrelation(BaseModel):
    snapshot = models.ForeignKey(CorrelationSnapshot, on_delete=models.CASCADE, related_name="peers")
    company = models.ForeignKey("marketdata.Company", on_delete=models.CASCADE, related_name="+")
    peer = models.ForeignKey("marketdata.Company", on_delete=models.CASCADE, related_name="+")
    correlation = models.FloatField()
    rank = models.PositiveSmallIntegerField()
    same_sector = models.BooleanField(default=False)

    class Meta:
        ordering = ["company", "rank"]
        constraints = [models.UniqueConstraint(fields=["snapshot", "company", "peer"], name="uniq_peer_pair")]
