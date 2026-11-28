from rest_framework.routers import DefaultRouter

from apps.backtesting import views

router = DefaultRouter()
router.register("runs", views.BacktestViewSet, basename="backtest")
urlpatterns = router.urls
