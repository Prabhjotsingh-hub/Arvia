import hashlib
import json

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from apps.core.context import get_context


class AuditLog(models.Model):
    id = models.BigAutoField(primary_key=True)
    organization = models.ForeignKey(
        "accounts.Organization", null=True, blank=True, on_delete=models.PROTECT, related_name="audit_logs"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    action = models.CharField(max_length=80, db_index=True)
    object_type = models.CharField(max_length=80, blank=True, db_index=True)
    object_id = models.CharField(max_length=64, blank=True)
    request_id = models.CharField(max_length=64, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True)
    entry_hash = models.CharField(max_length=64, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["organization", "id"])]

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            raise PermissionError("Audit entries are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit entries cannot be deleted.")

    @staticmethod
    def compute_hash(prev_hash, fields):
        blob = json.dumps(fields, sort_keys=True, default=str, separators=(",", ":"))
        return hashlib.sha256((prev_hash + blob).encode()).hexdigest()

    def hash_fields(self):
        return {
            "organization": str(self.organization_id) if self.organization_id else None,
            "user": str(self.user_id) if self.user_id else None,
            "action": self.action,
            "object_type": self.object_type,
            "object_id": self.object_id,
            "request_id": self.request_id,
            "payload": self.payload,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def record(cls, *, organization=None, user=None, action, object_type="", object_id="", payload=None):
        context = get_context()
        with transaction.atomic():
            last = (
                cls.objects.select_for_update()
                .filter(organization=organization)
                .order_by("-id")
                .first()
            )
            entry = cls(
                organization=organization,
                user=user if getattr(user, "pk", None) else None,
                action=action,
                object_type=object_type,
                object_id=str(object_id) if object_id else "",
                request_id=context.get("request_id", ""),
                ip_address=context.get("ip") or None,
                payload=payload or {},
                prev_hash=last.entry_hash if last else "",
            )
            entry.entry_hash = cls.compute_hash(entry.prev_hash, entry.hash_fields())
            entry.save()
        return entry
