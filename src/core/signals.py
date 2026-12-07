from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_profile(sender, instance, created, **kwargs):
    from .models import Organization, Profile

    if not Profile.objects.filter(user=instance).exists():
        org, _ = Organization.objects.get_or_create(slug="demo-desk", defaults={"name": "Demo Research Desk"})
        Profile.objects.create(user=instance, organization=org,
                               role=Profile.ROLE_ADMIN if instance.is_superuser else Profile.ROLE_ANALYST)
