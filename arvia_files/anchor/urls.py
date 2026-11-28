from django.urls import path

from . import views

urlpatterns = [
    path("", views.anchor_page, name="anchor"),
    path("api/chat", views.chat_api),
    path("api/tts", views.tts_api),
    path("api/context", views.context_api),
    path("api/status", views.ollama_status),
]
