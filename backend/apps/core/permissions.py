from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsOrgMember(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and (user.organization_id or user.is_superuser))


def role_required(*roles, allow_safe=False):
    allowed = set(roles)

    class RolePermission(BasePermission):
        def has_permission(self, request, view):
            user = request.user
            if not (user and user.is_authenticated):
                return False
            if user.is_superuser:
                return True
            if allow_safe and request.method in SAFE_METHODS:
                return bool(user.organization_id)
            return bool(user.organization_id) and user.role in allowed

    RolePermission.__name__ = "RoleRequired_" + "_".join(sorted(allowed))
    return RolePermission
