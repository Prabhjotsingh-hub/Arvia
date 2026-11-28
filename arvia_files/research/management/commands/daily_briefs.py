from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from market.universe import PILOT_UNIVERSE
from research import fusion


class Command(BaseCommand):
    help = "Generate draft research briefs for the pilot universe (schedule after market close)."

    def add_arguments(self, parser):
        parser.add_argument("--user", default="analyst", help="username that owns the drafts")
        parser.add_argument("--horizon", type=int, default=20, choices=[5, 20, 60])
        parser.add_argument("--symbols", nargs="*", default=PILOT_UNIVERSE)

    def handle(self, *args, **o):
        try:
            user = get_user_model().objects.get(username=o["user"])
        except get_user_model().DoesNotExist:
            raise CommandError(f"user {o['user']} not found (run bootstrap_demo first)")
        for s in o["symbols"]:
            try:
                b = fusion.save_brief(fusion.build_brief(s, o["horizon"]), user)
                self.stdout.write(f"  ✓ {s}: {b.get_view_display()} ({b.confidence:.1f}%)")
            except Exception as e:
                self.stderr.write(f"  ✗ {s}: {e}")
