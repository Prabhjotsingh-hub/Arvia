from django.urls import path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenBlacklistView, TokenRefreshView

from apps.accounts import views

router = DefaultRouter()
router.register("users", views.UserViewSet, basename="user")
router.register("api-keys", views.ApiKeyViewSet, basename="api-key")

urlpatterns = [
    path("onboard/", views.OnboardView.as_view()),
    path("token/", views.TokenView.as_view()),
    path("token/refresh/", TokenRefreshView.as_view()),
    path("token/logout/", TokenBlacklistView.as_view()),
    path("me/", views.MeView.as_view()),
    path("organization/", views.OrganizationView.as_view()),
    path("organization/acknowledge-disclosure/", views.AcknowledgeDisclosureView.as_view()),
] + router.urls
