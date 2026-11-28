import logging

from django.conf import settings
from django.db import transaction

from apps.audit.models import AuditLog
from apps.core.exceptions import InsufficientDataError
from apps.core.utils import canonical_hash
from apps.correlation.models import CorrelationSnapshot
from apps.correlation.services import peer_signal_from_db
from apps.forecasting.models import Forecast
from apps.fusion.disclosure import DISCLOSURE_TEXT
from apps.fusion.engine import FusionEngine
from apps.fusion.models import ResearchBrief
from apps.marketdata.services import StalenessService
from apps.sentiment.models import SentimentDigest

logger = logging.getLogger(__name__)


class BriefService:
    def __init__(self, engine=None):
        self.engine = engine or FusionEngine()

    def generate(self, company, horizon, as_of, *, forecast=None, digest=None, snapshot=None, pipeline_run=None, actor=None, organization=None):
        forecast = forecast or Forecast.objects.filter(company=company, horizon=horizon, as_of__lte=as_of).order_by("-as_of").first()
        if forecast is None:
            raise InsufficientDataError(f"{company.symbol}: no forecast available for horizon {horizon}")
        digest = digest or SentimentDigest.objects.filter(company=company, date__lte=as_of).order_by("-date").first()
        snapshot = snapshot or CorrelationSnapshot.objects.filter(symbols__contains=[company.symbol], as_of__lte=as_of).order_by("-as_of").first()
        value, peers_used, peers = peer_signal_from_db(company, snapshot, horizon, as_of)
        correlation = {
            "value": value,
            "peers_used": peers_used,
            "peers": peers,
            "avg_correlation": snapshot.avg_correlation if snapshot else None,
            "breakdown": snapshot.breakdown_flag if snapshot else False,
        }
        staleness = StalenessService.report(company)
        output = self.engine.fuse(forecast=forecast, digest=digest, correlation=correlation, staleness=staleness, horizon=horizon)
        data_versions = {
            "forecast_id": str(forecast.pk),
            "forecast_models": forecast.models_used,
            "forecast_as_of": forecast.as_of.isoformat(),
            "digest_id": str(digest.pk) if digest else None,
            "digest_date": digest.date.isoformat() if digest else None,
            "snapshot_id": str(snapshot.pk) if snapshot else None,
            "snapshot_as_of": snapshot.as_of.isoformat() if snapshot else None,
            "fusion_weights": self.engine.weights,
        }
        content_hash = canonical_hash(
            {
                "company": str(company.pk),
                "as_of": as_of.isoformat(),
                "horizon": horizon,
                "direction": output.direction,
                "score": round(output.score, 4),
                "confidence": round(output.confidence, 4),
                "data_versions": data_versions,
                "risks": [(r["code"], r["severity"]) for r in output.risks],
            }
        )
        with transaction.atomic():
            current = (
                ResearchBrief.objects.select_for_update()
                .filter(company=company, as_of_date=as_of, horizon=horizon, is_current=True)
                .first()
            )
            if current and current.content_hash == content_hash:
                return current
            version = current.version + 1 if current else 1
            if current:
                current.is_current = False
                current.save(update_fields=["is_current", "updated_at"])
            brief = ResearchBrief.objects.create(
                company=company,
                as_of_date=as_of,
                horizon=horizon,
                version=version,
                is_current=True,
                direction=output.direction,
                direction_label=output.label,
                view_score=output.score,
                confidence=output.confidence,
                raw_confidence=output.raw_confidence,
                confidence_band=output.band,
                reasoning=output.reasoning,
                risks=output.risks,
                mitigations=output.mitigations,
                components=output.components,
                staleness=staleness,
                data_versions=data_versions,
                disclosure=DISCLOSURE_TEXT,
                content_hash=content_hash,
                max_risk_severity=output.max_risk_severity,
                forecast=forecast,
                digest=digest,
                snapshot=snapshot,
                pipeline_run=pipeline_run,
            )
            AuditLog.record(
                organization=organization,
                user=actor,
                action="brief.generate",
                object_type="research_brief",
                object_id=brief.pk,
                payload={
                    "symbol": company.symbol,
                    "horizon": horizon,
                    "version": version,
                    "content_hash": content_hash,
                    "data_versions": data_versions,
                },
            )
        return brief
