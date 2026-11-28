from django.urls import path

from . import views

urlpatterns = [
    path("", views.brief_list, name="brief_list"),
    path("new", views.brief_create, name="brief_create"),
    path("brief/<int:pk>/", views.brief_detail, name="brief_detail"),
    path("brief/<int:pk>/review", views.brief_review, name="brief_review"),
    path("correlation/", views.correlation_page, name="correlation"),
]
