from django.db import models

from apps.core.models import BaseModel


class ModelVersion(BaseModel):
    class Runtime(models.TextChoices):
        TORCH = "torch", "PyTorch"
        GBDT = "gbdt", "Gradient boosted trees"
        BASELINE = "baseline", "Rule baseline"

    name = models.CharField(max_length=80)
    version_tag = models.CharField(max_length=40, default="v1")
    family = models.CharField(max_length=80)
    runtime = models.CharField(max_length=16, choices=Runtime.choices, default=Runtime.TORCH)
    market = models.CharField(max_length=8, default="NSE")
    horizon = models.PositiveIntegerField(default=5)
    artifact_path = models.CharField(max_length=500, blank=True)
    artifact_sha256 = models.CharField(max_length=64, blank=True)
    config = models.JSONField(default=dict, blank=True)
    metrics = models.JSONField(default=dict, blank=True)
    weight = models.FloatField(default=1.0)
    is_active = models.BooleanField(default=False, db_index=True)
    trained_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["market", "horizon", "name"]
        constraints = [
            models.UniqueConstraint(fields=["name", "version_tag", "market", "horizon"], name="uniq_model_version")
        ]

    def __str__(self):
        return f"{self.name}:{self.version_tag}:{self.market}:h{self.horizon}"


class Forecast(BaseModel):
    company = models.ForeignKey("marketdata.Company", on_delete=models.CASCADE, related_name="forecasts")
    as_of = models.DateField(db_index=True)
    horizon = models.PositiveIntegerField()
    direction = models.SmallIntegerField()
    label = models.CharField(max_length=8)
    prob_up = models.FloatField()
    prob_hold = models.FloatField()
    prob_down = models.FloatField()
    expected_return = models.FloatField()
    volatility = models.FloatField()
    price_target = models.FloatField()
    last_close = models.FloatField()
    agreement = models.FloatField()
    n_models = models.PositiveIntegerField()
    regime = models.CharField(max_length=24)
    regime_score = models.FloatField(default=0.5)
    latency_ms = models.FloatField(default=0.0)
    last_bar_date = models.DateField(null=True, blank=True)
    models_used = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-as_of"]
        constraints = [models.UniqueConstraint(fields=["company", "as_of", "horizon"], name="uniq_forecast")]
        indexes = [models.Index(fields=["company", "horizon", "-as_of"])]


class ModelPrediction(BaseModel):
    forecast = models.ForeignKey(Forecast, on_delete=models.CASCADE, related_name="predictions")
    model_version = models.ForeignKey(ModelVersion, null=True, on_delete=models.SET_NULL, related_name="predictions")
    model_label = models.CharField(max_length=120)
    prob_up = models.FloatField()
    prob_hold = models.FloatField()
    prob_down = models.FloatField()
    expected_return = models.FloatField()
    volatility = models.FloatField()
    price_target = models.FloatField()
    weight = models.FloatField(default=1.0)
    latency_ms = models.FloatField(default=0.0)
