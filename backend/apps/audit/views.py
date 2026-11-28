from django_filters import rest_framework as filters
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.models import AuditLog
from apps.audit.serializers import AuditLogSerializer
from apps.core.mixins import OrgScopedMixin
from apps.core.permissions import role_required


class AuditFilter(filters.FilterSet):
    action = filters.CharFilter(lookup_expr="istartswith")
    object_type = filters.CharFilter()
    since = filters.DateTimeFilter(field_name="created_at", lookup_expr="gte")
    until = filters.DateTimeFilter(field_name="created_at", lookup_expr="lte")

    class Meta:
        model = AuditLog
        fields = ["action", "object_type", "object_id", "user"]


class AuditLogViewSet(OrgScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditLogSerializer
    permission_classes = [role_required("admin")]
    filterset_class = AuditFilter
    ordering = ["-id"]
    ordering_fields = ["id", "created_at"]

    def get_queryset(self):
        return self.scope_to_org(AuditLog.objects.select_related("user"))

    @action(detail=False, methods=["get"])
    def verify(self, request):
        queryset = self.scope_to_org(AuditLog.objects.all()).order_by("id")
        previous = ""
        checked = 0
        for entry in queryset.iterator(chunk_size=500):
            expected = AuditLog.compute_hash(previous, entry.hash_fields())
            if entry.prev_hash != previous or entry.entry_hash != expected:
                return Response({"valid": False, "broken_at": entry.id, "checked": checked})
            previous = entry.entry_hash
            checked += 1
        return Response({"valid": True, "checked": checked})
