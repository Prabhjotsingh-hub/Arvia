from rest_framework.routers import DefaultRouter

from apps.pipeline import views

router = DefaultRouter()
router.register("runs", views.PipelineRunViewSet, basename="pipeline-run")
urlpatterns = router.urls
