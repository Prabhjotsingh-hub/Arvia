import logging

log = logging.getLogger("arvia.audit")

AUDITED_PREFIXES = ("/api/", "/research/", "/anchor/api/", "/models/")


def org_of(user):
    try:
        return user.profile.organization
    except Exception:
        return None


class AuditLogMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path
        if path.startswith(AUDITED_PREFIXES) and getattr(request, "user", None) and request.user.is_authenticated:
            try:
                from .models import AuditLog

                AuditLog.objects.create(
                    user=request.user, organization=org_of(request.user),
                    action=path.strip("/").split("/")[0] + ":" + request.method.lower(),
                    path=path[:300], method=request.method, status=response.status_code,
                    ip=(request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
                        or request.META.get("REMOTE_ADDR")),
                    detail={k: v for k, v in request.GET.items()} if request.GET else {},
                )
            except Exception as exc:
                log.warning("audit log failed: %s", exc)
        return response
