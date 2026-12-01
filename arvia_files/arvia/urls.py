from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from django.views.decorators.cache import never_cache

from core import views as core_views
from forecasting import views as fc_views
from research import views as research_views

admin.site.site_header = "ARVIA administration"
admin.site.site_title = "ARVIA"

urlpatterns = [
    path("", core_views.dashboard, name="dashboard"),
    path("digest/", core_views.daily_digest, name="daily_digest"),
    path("screener/", fc_views.screener, name="screener"),
    path("tools/", core_views.tools, name="tools"),
    path("about/", core_views.disclosure, name="disclosure"),
    path("models/", fc_views.model_lab, name="model_lab"),
    path("research/", include("research.urls")),
    path("anchor/", include("anchor.urls")),
    path("api/market/", include("market.urls")),
    path("api/", include("forecasting.urls")),
    path("api/watchlist", core_views.watchlist_api),
    path("api/holdings", core_views.holdings_api),
    path("api/research/brief/<str:symbol>", research_views.brief_api),
    path("api/research/correlation", research_views.correlation_api),
    path(
        "accounts/login/",
        never_cache(auth_views.LoginView.as_view(template_name="registration/login.html", redirect_authenticated_user=True)),
        name="login",
    ),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("admin/", admin.site.urls),
]
