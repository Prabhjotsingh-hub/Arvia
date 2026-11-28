from django.contrib import admin

from .models import PredictionLog


@admin.register(PredictionLog)
class PredictionLogAdmin(admin.ModelAdmin):
    list_display = ("symbol", "horizon", "as_of", "model", "prob_up", "expected_return", "correct")
    list_filter = ("horizon", "model", "correct")
    search_fields = ("symbol",)
