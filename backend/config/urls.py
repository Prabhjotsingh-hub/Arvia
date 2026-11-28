from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/market/", include("apps.marketdata.urls")),
    path("api/v1/sentiment/", include("apps.sentiment.urls")),
    path("api/v1/forecasting/", include("apps.forecasting.urls")),
    path("api/v1/correlation/", include("apps.correlation.urls")),
    path("api/v1/research/", include("apps.fusion.urls")),
    path("api/v1/pipeline/", include("apps.pipeline.urls")),
    path("api/v1/backtesting/", include("apps.backtesting.urls")),
    path("api/v1/assistant/", include("apps.assistant.urls")),
    path("api/v1/audit/", include("apps.audit.urls")),
]
