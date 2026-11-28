from django.urls import path

from apps.core.views import HealthView, ReadinessView

urlpatterns = [
    path("health/", HealthView.as_view()),
    path("ready/", ReadinessView.as_view()),
]
