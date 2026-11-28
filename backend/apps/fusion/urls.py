from rest_framework.routers import DefaultRouter

from apps.fusion import views

router = DefaultRouter()
router.register("briefs", views.BriefViewSet, basename="brief")
urlpatterns = router.urls
