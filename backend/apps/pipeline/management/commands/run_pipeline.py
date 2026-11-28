from django.core.management.base import BaseCommand

from apps.pipeline.models import PipelineRun
from apps.pipeline.orchestrator import ALL_STAGES, PipelineOrchestrator


class Command(BaseCommand):
    help = "Execute the full ARVIA research pipeline synchronously."

    def add_arguments(self, parser):
        parser.add_argument("--symbols", nargs="*")
        parser.add_argument("--horizons", nargs="*", type=int)
        parser.add_argument("--stages", nargs="*", choices=list(ALL_STAGES))
        parser.add_argument("--as-of")

    def handle(self, *args, **options):
        params = {}
        if options["symbols"]:
            params["symbols"] = options["symbols"]
        if options["horizons"]:
            params["horizons"] = options["horizons"]
        if options["stages"]:
            params["stages"] = options["stages"]
        if options["as_of"]:
            params["as_of"] = options["as_of"]
        run = PipelineRun.objects.create(trigger=PipelineRun.Trigger.CLI, params=params)
        PipelineOrchestrator(run).execute()
        run.refresh_from_db()
        self.stdout.write(f"status={run.status} latency_ms={run.latency_ms:.0f} briefs={run.summary.get('briefs')}")
        for stage in run.stages.all():
            self.stdout.write(f"  {stage.name:<16} {stage.status:<8} {stage.duration_ms or 0:>9.0f} ms {stage.error}")
