from rest_framework.routers import DefaultRouter

from apps.marketdata import views

router = DefaultRouter()
router.register("companies", views.CompanyViewSet, basename="company")
router.register("news", views.NewsViewSet, basename="news")
router.register("watchlist", views.WatchlistViewSet, basename="watchlist")
urlpatterns = router.urls
