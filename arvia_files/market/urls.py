from django.urls import path

from . import views

urlpatterns = [
    path("search", views.search),
    path("quote/<str:symbol>", views.quote),
    path("chart/<str:symbol>", views.chart),
    path("snapshot", views.snapshot),
    path("news/<str:symbol>", views.news_view),
    path("close-brief", views.close_brief),
    path("drawdowns", views.drawdowns),
]
