from django.apps import AppConfig


class ForecastingConfig(AppConfig):
    name = "forecasting"

    def ready(self):
        import os
        import sys
        import threading

        is_server = any(x in " ".join(sys.argv) for x in ("runserver", "gunicorn", "uvicorn", "daphne"))
        if not is_server or (("runserver" in sys.argv) and os.environ.get("RUN_MAIN") != "true"):
            return

        def warm():
            try:
                from .ml.inference import get_forecaster

                fc = get_forecaster()
                if fc.ready:
                    fc.panel()
            except Exception as exc:  # pragma: no cover
                import logging

                logging.getLogger("arvia.forecasting").warning("warm-up failed: %s", exc)

        threading.Thread(target=warm, daemon=True).start()
