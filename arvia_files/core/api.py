import json
from functools import wraps

from django.http import JsonResponse


def api_login_required(view):
    @wraps(view)
    def wrapper(request, *a, **kw):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "authentication required"}, status=401)
        return view(request, *a, **kw)
    return wrapper


def body(request) -> dict:
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.body:
        try:
            return json.loads(request.body.decode() or "{}")
        except (ValueError, UnicodeDecodeError):
            return {}
    return {}


def param(request, name, default=None):
    d = body(request)
    return d.get(name, request.GET.get(name, default))


def ok(data, status=200):
    return JsonResponse(data, status=status, safe=not isinstance(data, list))


def err(msg, status=400):
    return JsonResponse({"error": msg}, status=status)
