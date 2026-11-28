from django.urls import path

from . import views

urlpatterns = [
    path("status", views.status),
    path("predict", views.predict),
    path("predict/all", views.predict_all),
    path("metrics", views.metrics),
    path("reload", views.reload_models),
]
