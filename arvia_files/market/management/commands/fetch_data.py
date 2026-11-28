from concurrent.futures import ThreadPoolExecutor

from django.core.management.base import BaseCommand

from market import providers
from market.universe import INDICES, TRAINING_UNIVERSE


class Command(BaseCommand):
    help = "Download / refresh daily OHLCV for the whole coverage universe and indices."

    def add_arguments(self, parser):
        parser.add_argument("--workers", type=int, default=8)

    def handle(self, *args, **o):
        syms = TRAINING_UNIVERSE + list(INDICES.values())
        ok = 0

        def one(s):
            try:
                df = providers.get_history(s, refresh=True, allow_stale=False)
                return s, len(df), df.index.max().date(), None
            except Exception as e:
                return s, 0, None, str(e)

        with ThreadPoolExecutor(o["workers"]) as ex:
            for s, n, last, e in ex.map(one, syms):
                if e:
                    self.stderr.write(f"  ✗ {s}: {e}")
                else:
                    ok += 1
                    self.stdout.write(f"  ✓ {s:<12} {n:>6} rows  → {last}")
        self.stdout.write(self.style.SUCCESS(f"{ok}/{len(syms)} series refreshed into {providers.RAW_DIR}"))
