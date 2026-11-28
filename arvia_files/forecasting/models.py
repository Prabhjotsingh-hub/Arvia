from django.db import models


class PredictionLog(models.Model):

    created_at = models.DateTimeField(auto_now_add=True)
    symbol = models.CharField(max_length=32, db_index=True)
    horizon = models.PositiveSmallIntegerField()
    as_of = models.DateField(db_index=True)
    model = models.CharField(max_length=40, default="Ensemble")
    prob_up = models.FloatField()
    expected_return = models.FloatField()
    base_close = models.FloatField()
    realized_close = models.FloatField(null=True, blank=True)
    realized_return = models.FloatField(null=True, blank=True)
    correct = models.BooleanField(null=True, blank=True)

    class Meta:
        unique_together = [("symbol", "horizon", "as_of", "model")]
        ordering = ["-as_of"]

    def __str__(self):
        return f"{self.symbol} {self.horizon}d @ {self.as_of}: p_up={self.prob_up:.2f}"
