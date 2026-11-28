from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.models import Holding, Organization, Profile, WatchlistItem
from market.universe import DEFAULT_WATCHLIST


class Command(BaseCommand):
    help = "Create a demo organisation with analyst / reviewer / admin users and sample holdings."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="arvia@2026")

    def handle(self, *args, **o):
        U = get_user_model()
        org, _ = Organization.objects.get_or_create(slug="demo-desk", defaults={"name": "Demo Research Desk"})
        users = [("admin", "admin", True), ("analyst", "analyst", False), ("reviewer", "compliance", False)]
        for username, role, su in users:
            u, created = U.objects.get_or_create(username=username, defaults={"email": f"{username}@arvia.local"})
            if created:
                u.set_password(o["password"])
            u.is_staff = u.is_superuser = su
            u.save()
            Profile.objects.update_or_create(user=u, defaults={"organization": org, "role": role})
            for i, s in enumerate(DEFAULT_WATCHLIST):
                WatchlistItem.objects.get_or_create(user=u, symbol=s, defaults={"position": i})
        a = U.objects.get(username="analyst")
        if not Holding.objects.filter(user=a).exists():
            for s, q, c in [("RELIANCE", 40, 1280), ("TCS", 15, 2550), ("HDFCBANK", 60, 760), ("INFY", 30, 1180)]:
                Holding.objects.create(user=a, symbol=s, quantity=q, avg_cost=c)
        self.stdout.write(self.style.SUCCESS(
            f"Demo ready. Log in as analyst / reviewer / admin with password '{o['password']}'."))
