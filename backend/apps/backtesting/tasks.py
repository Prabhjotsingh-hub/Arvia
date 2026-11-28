from celery import shared_task

from apps.backtesting.engine import BacktestEngine
from apps.backtesting.models import BacktestRun


@shared_task(bind=True, soft_time_limit=3300, time_limit=3600)
def run_backtest_task(self, run_id):
    run = BacktestRun.objects.get(pk=run_id)
    BacktestEngine(run).execute()
    return {"run_id": str(run.pk), "status": run.status, "sharpe": run.metrics.get("sharpe"), "dsr": run.metrics.get("dsr")}
