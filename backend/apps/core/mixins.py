class OrgScopedMixin:
    org_lookup = "organization"

    def user_org(self):
        return getattr(self.request.user, "organization", None)

    def scope_to_org(self, queryset):
        user = self.request.user
        if user.is_superuser and not user.organization_id:
            return queryset
        return queryset.filter(**{self.org_lookup: user.organization})
