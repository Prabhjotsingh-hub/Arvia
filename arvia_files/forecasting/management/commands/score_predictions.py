import numpy as np
import pandas as pd
from django.core.management.base import BaseCommand

from forecasting.models import PredictionLog
from market import providers


class Command(BaseCommand):
    help = "Score logged live forecasts whose horizon has elapsed (continuous validation)."

    def handle(self, *args, **o):
        n = 0
        for p in PredictionLog.objects.filter(correct=None):
            try:
                df = providers.get_history(p.symbol)
            except providers.DataUnavailable:
                continue
            idx = df.index.searchsorted(pd.Timestamp(p.as_of))
            j = idx + p.horizon
            if j >= len(df):
                continue
            rc = float(df["Close"].iloc[j])
            p.realized_close = rc
            p.realized_return = float(np.log(rc / p.base_close))
            p.correct = (p.realized_return > 0) == (p.prob_up >= 0.5)
            p.save()
            n += 1
        scored = PredictionLog.objects.exclude(correct=None)
        acc = scored.filter(correct=True).count() / max(scored.count(), 1)
        self.stdout.write(self.style.SUCCESS(f"Scored {n} matured forecasts. Live accuracy so far: "
                                             f"{100 * acc:.1f}% over {scored.count()} forecasts."))
