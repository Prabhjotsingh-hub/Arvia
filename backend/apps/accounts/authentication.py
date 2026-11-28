from django.utils import timezone
from django.utils.crypto import constant_time_compare
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


class ApiKeyAuthentication(BaseAuthentication):
    keyword = "Api-Key"

    def authenticate(self, request):
        header = request.headers.get("Authorization", "")
        raw = None
        if header.startswith(self.keyword + " "):
            raw = header[len(self.keyword) + 1 :].strip()
        elif request.headers.get("X-API-Key"):
            raw = request.headers["X-API-Key"].strip()
        if not raw:
            return None
        from apps.accounts.models import ApiKey

        prefix = raw.split(".", 1)[0]
        key = (
            ApiKey.objects.select_related("created_by", "organization")
            .filter(prefix=prefix, revoked_at__isnull=True)
            .first()
        )
        if key is None or not constant_time_compare(key.key_hash, ApiKey.hash(raw)):
            raise AuthenticationFailed("Invalid API key.")
        if not key.is_active or not key.created_by.is_active or not key.organization.is_active:
            raise AuthenticationFailed("API key is expired or disabled.")
        ApiKey.objects.filter(pk=key.pk).update(last_used_at=timezone.now())
        return key.created_by, key

    def authenticate_header(self, request):
        return self.keyword
