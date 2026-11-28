from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.correlation import views

router = DefaultRouter()
router.register("snapshots", views.SnapshotViewSet, basename="corr-snapshot")
urlpatterns = [path("build/", views.BuildView.as_view())] + router.urls
