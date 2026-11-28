from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.forecasting import views

router = DefaultRouter()
router.register("forecasts", views.ForecastViewSet, basename="forecast")
router.register("models", views.ModelVersionViewSet, basename="model-version")
urlpatterns = [path("run/", views.RunForecastView.as_view())] + router.urls
