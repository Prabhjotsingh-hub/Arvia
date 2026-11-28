from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.accounts.models import ApiKey, User
from apps.accounts.serializers import (
    ApiKeyCreateSerializer, ApiKeySerializer, ArviaTokenSerializer, OnboardSerializer,
    OrganizationSerializer, UserCreateSerializer, UserSerializer,
)
from apps.audit.models import AuditLog
from apps.core.mixins import OrgScopedMixin
from apps.core.permissions import role_required


class TokenView(TokenObtainPairView):
    serializer_class = ArviaTokenSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "onboard"


class OnboardView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "onboard"

    def post(self, request):
        serializer = OnboardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = serializer.save()
        return Response(result, status=status.HTTP_201_CREATED)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(role=request.user.role)
        return Response(serializer.data)


class OrganizationView(APIView):
    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [role_required("admin")()]

    def get(self, request):
        return Response(OrganizationSerializer(request.user.organization).data)

    def patch(self, request):
        serializer = OrganizationSerializer(request.user.organization, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="organization.update",
            object_type="organization", object_id=request.user.organization_id, payload=request.data,
        )
        return Response(serializer.data)


class AcknowledgeDisclosureView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        organization = request.user.organization
        organization.disclosure_acknowledged_at = timezone.now()
        organization.save(update_fields=["disclosure_acknowledged_at", "updated_at"])
        AuditLog.record(
            organization=organization, user=request.user, action="organization.disclosure_ack",
            object_type="organization", object_id=organization.pk,
        )
        return Response({"acknowledged_at": organization.disclosure_acknowledged_at})


class UserViewSet(OrgScopedMixin, viewsets.ModelViewSet):
    org_lookup = "organization"
    permission_classes = [role_required("admin")]
    search_fields = ["email", "full_name"]
    filterset_fields = ["role", "is_active"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return self.scope_to_org(User.objects.all())

    def get_serializer_class(self):
        return UserCreateSerializer if self.action == "create" else UserSerializer

    def perform_destroy(self, instance):
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])
        AuditLog.record(
            organization=self.request.user.organization, user=self.request.user,
            action="user.deactivate", object_type="user", object_id=instance.pk,
        )


class ApiKeyViewSet(
    OrgScopedMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    permission_classes = [role_required("admin")]
    serializer_class = ApiKeySerializer

    def get_queryset(self):
        return self.scope_to_org(ApiKey.objects.all())

    def create(self, request):
        serializer = ApiKeyCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key, raw = ApiKey.issue(
            organization=request.user.organization, created_by=request.user, **serializer.validated_data
        )
        AuditLog.record(
            organization=request.user.organization, user=request.user, action="apikey.issue",
            object_type="apikey", object_id=key.pk, payload={"name": key.name},
        )
        return Response({**ApiKeySerializer(key).data, "key": raw}, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        instance.revoked_at = timezone.now()
        instance.save(update_fields=["revoked_at", "updated_at"])
        AuditLog.record(
            organization=self.request.user.organization, user=self.request.user,
            action="apikey.revoke", object_type="apikey", object_id=instance.pk,
        )
