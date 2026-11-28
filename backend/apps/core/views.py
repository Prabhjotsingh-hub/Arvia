from django.core.cache import cache
from django.db import connection
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        return Response({"status": "ok"})


class ReadinessView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        checks = {}
        try:
            connection.ensure_connection()
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error: {exc}"
        try:
            cache.set("arvia:readiness", "1", 5)
            checks["cache"] = "ok" if cache.get("arvia:readiness") == "1" else "error"
        except Exception as exc:
            checks["cache"] = f"error: {exc}"
        healthy = all(value == "ok" for value in checks.values())
        return Response(
            {"status": "ready" if healthy else "degraded", "checks": checks},
            status=200 if healthy else 503,
        )
