import time
import uuid

from apps.core.context import reset_context, set_context


class RequestContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
        ip = forwarded or request.META.get("REMOTE_ADDR")
        token = set_context(request_id=request_id, ip=ip, path=request.path)
        request.request_id = request_id
        started = time.perf_counter()
        try:
            response = self.get_response(request)
        finally:
            reset_context(token)
        response["X-Request-ID"] = request_id
        response["X-Response-Time-ms"] = str(int((time.perf_counter() - started) * 1000))
        return response
