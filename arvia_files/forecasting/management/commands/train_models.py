import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from forecasting.ml.dataset import make_panel
from forecasting.ml.training import ALL_MODELS, run_training


class Command(BaseCommand):
    help = ("Build the feature panel from fresh data and train / evaluate / deploy all ARVIA models "
            "(LightGBM, XGBoost + 7 deep-learning architectures).")

    def add_arguments(self, parser):
        parser.add_argument("--models", nargs="*", choices=ALL_MODELS, help="subset of models (default: all 9)")
        parser.add_argument("--epochs", type=int, default=10, help="max epochs for DL models (early stopping on)")
        parser.add_argument("--hidden", type=int, default=32, help="hidden size for DL models")
        parser.add_argument("--no-refit", action="store_true", help="skip refitting on all labelled data")
        parser.add_argument("--quick", action="store_true", help="GBDT models only (≈5 min on a laptop)")
        parser.add_argument("--refresh-data", action="store_true", help="re-download market data first")

    def handle(self, *args, **o):
        logging.getLogger("arvia").setLevel(logging.INFO)
        t = time.time()
        models = o["models"] or (["LightGBM", "XGBoost"] if o["quick"] else ALL_MODELS)
        self.stdout.write("Building feature panel …")
        panel = make_panel(refresh=o["refresh_data"])
        self.stdout.write(f"  panel: {panel.shape[0]:,} rows × {panel.shape[1]} cols, "
                          f"{panel['Ticker'].nunique()} tickers, {panel.index.min().date()} → {panel.index.max().date()}")
        run_training(panel, settings.ARVIA_ARTIFACT_DIR, models=models, refit=not o["no_refit"],
                     dl_epochs=o["epochs"], dl_hidden=o["hidden"], progress=lambda m: self.stdout.write("  " + m))
        from forecasting.ml.inference import get_forecaster

        get_forecaster().reload()
        self.stdout.write(self.style.SUCCESS(f"Training finished in {(time.time() - t) / 60:.1f} min → "
                                             f"{settings.ARVIA_ARTIFACT_DIR}"))
