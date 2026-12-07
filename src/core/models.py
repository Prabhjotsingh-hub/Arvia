from django.conf import settings
from django.db import models


class Organization(models.Model):

    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    sebi_registration = models.CharField(
        max_length=64, blank=True,
        help_text="Partner's own RA/IA registration number (ARVIA itself is not registered).")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Profile(models.Model):
    ROLE_ANALYST, ROLE_COMPLIANCE, ROLE_ADMIN = "analyst", "compliance", "admin"
    ROLES = [(ROLE_ANALYST, "Research analyst"), (ROLE_COMPLIANCE, "Compliance reviewer"),
             (ROLE_ADMIN, "Organisation admin")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="members")
    role = models.CharField(max_length=20, choices=ROLES, default=ROLE_ANALYST)
    accepted_disclosure_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user} @ {self.organization} ({self.role})"


class WatchlistItem(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="watchlist")
    symbol = models.CharField(max_length=32)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        unique_together = [("user", "symbol")]

    def __str__(self):
        return self.symbol


class Holding(models.Model):

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="holdings")
    symbol = models.CharField(max_length=32)
    quantity = models.DecimalField(max_digits=14, decimal_places=2)
    avg_cost = models.DecimalField(max_digits=14, decimal_places=2)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["symbol"]

    def __str__(self):
        return f"{self.symbol} × {self.quantity}"


class AuditLog(models.Model):

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    organization = models.ForeignKey(Organization, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=64)
    path = models.CharField(max_length=300)
    method = models.CharField(max_length=8)
    status = models.PositiveSmallIntegerField(default=0)
    ip = models.GenericIPAddressField(null=True, blank=True)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.user} {self.action} {self.path}"
