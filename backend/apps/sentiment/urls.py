from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.sentiment import views

router = DefaultRouter()
router.register("digests", views.DigestViewSet, basename="digest")
urlpatterns = [path("analyze/", views.AnalyzeView.as_view())] + router.urls
