from rest_framework import serializers

from apps.audit.models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    user_email = serializers.CharField(source="user.email", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id", "action", "object_type", "object_id", "user_email", "request_id",
            "ip_address", "payload", "prev_hash", "entry_hash", "created_at",
        ]
        read_only_fields = fields
