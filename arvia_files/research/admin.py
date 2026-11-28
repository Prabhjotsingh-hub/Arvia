from django.contrib import admin

from .models import ResearchBrief


@admin.register(ResearchBrief)
class ResearchBriefAdmin(admin.ModelAdmin):
    list_display = ("symbol", "horizon", "as_of", "view", "confidence", "model_agreement", "status",
                    "organization", "created_by", "created_at")
    list_filter = ("organization", "status", "view", "horizon")
    search_fields = ("symbol", "company")
