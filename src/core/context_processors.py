from django.conf import settings


def arvia(request):
    org = None
    if getattr(request, "user", None) and request.user.is_authenticated:
        try:
            org = request.user.profile.organization
        except Exception:
            org = None
    return {"ARVIA_DISCLOSURE": settings.ARVIA_DISCLOSURE, "current_org": org}
