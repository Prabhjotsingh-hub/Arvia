from django.contrib import admin

from .models import AuditLog, Holding, Organization, Profile, WatchlistItem


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "sebi_registration", "created_at")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "organization", "role", "accepted_disclosure_at")
    list_filter = ("organization", "role")


admin.site.register(WatchlistItem)
admin.site.register(Holding)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "organization", "action", "path", "status", "ip")
    list_filter = ("organization", "action", "status")
    search_fields = ("path", "user__username")
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
