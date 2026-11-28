import uuid

from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils.text import slugify
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import ApiKey, Organization, User
from apps.audit.models import AuditLog


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ["id", "name", "slug", "tier", "data_retention_days", "disclosure_acknowledged_at", "created_at"]
        read_only_fields = ["id", "slug", "tier", "created_at"]


class UserSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(source="organization.name", read_only=True, default=None)

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "role", "organization", "organization_name", "is_active", "date_joined"]
        read_only_fields = ["id", "organization", "date_joined"]


class UserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=10)

    class Meta:
        model = User
        fields = ["id", "email", "full_name", "role", "password"]
        read_only_fields = ["id"]

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        validate_password(attrs["password"])
        return attrs

    def create(self, validated_data):
        request = self.context["request"]
        user = User.objects.create_user(organization=request.user.organization, **validated_data)
        AuditLog.record(
            organization=request.user.organization,
            user=request.user,
            action="user.create",
            object_type="user",
            object_id=user.pk,
            payload={"email": user.email, "role": user.role},
        )
        return user


class ArviaTokenSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["org"] = str(user.organization_id) if user.organization_id else None
        token["role"] = user.role
        token["email"] = user.email
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        AuditLog.record(organization=self.user.organization, user=self.user, action="auth.login")
        return data


class OnboardSerializer(serializers.Serializer):
    organization_name = serializers.CharField(max_length=160)
    full_name = serializers.CharField(max_length=160)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=10)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        validate_password(attrs["password"])
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        slug = f"{slugify(validated_data['organization_name'])[:60]}-{uuid.uuid4().hex[:6]}"
        organization = Organization.objects.create(name=validated_data["organization_name"], slug=slug)
        user = User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            full_name=validated_data["full_name"],
            organization=organization,
            role=User.Role.ADMIN,
        )
        AuditLog.record(
            organization=organization, user=user, action="organization.onboard",
            object_type="organization", object_id=organization.pk,
        )
        refresh = RefreshToken.for_user(user)
        refresh["org"] = str(organization.pk)
        refresh["role"] = user.role
        return {
            "organization": OrganizationSerializer(organization).data,
            "user": UserSerializer(user).data,
            "refresh": str(refresh),
            "access": str(refresh.access_token),
        }

    def to_representation(self, instance):
        return instance


class ApiKeySerializer(serializers.ModelSerializer):
    class Meta:
        model = ApiKey
        fields = ["id", "name", "prefix", "scopes", "last_used_at", "expires_at", "revoked_at", "created_at"]
        read_only_fields = fields


class ApiKeyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    scopes = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)
