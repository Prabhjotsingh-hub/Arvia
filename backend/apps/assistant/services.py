import logging
import re
import time

from apps.fusion.disclosure import SHORT_DISCLOSURE, sanitize_output
from apps.fusion.models import ResearchBrief
from apps.marketdata.selectors import companies_for_org

from apps.assistant.llm import SYSTEM_PROMPT, TemplateClient, get_llm
from apps.assistant.models import Message

logger = logging.getLogger(__name__)


class AssistantService:
    def detect_companies(self, text, organization):
        lowered = text.lower()
        matched = []
        for company in companies_for_org(organization):
            base = company.symbol.split(".")[0].lower()
            name_key = " ".join(company.name.lower().split()[:2])
            if re.search(rf"\b{re.escape(base)}\b", lowered) or name_key in lowered:
                matched.append(company)
        return matched

    def context_briefs(self, text, organization, limit=3):
        companies = self.detect_companies(text, organization)
        queryset = ResearchBrief.objects.filter(is_current=True).select_related("company")
        if companies:
            queryset = queryset.filter(company__in=companies)
        else:
            queryset = queryset.filter(company__in=companies_for_org(organization))
        queryset = queryset.order_by("company_id", "-as_of_date", "-version")
        seen, briefs = set(), []
        for brief in queryset:
            if brief.company_id in seen:
                continue
            seen.add(brief.company_id)
            briefs.append(brief)
        briefs.sort(key=lambda b: b.confidence, reverse=True)
        return briefs[:limit]

    @staticmethod
    def render(brief):
        return {
            "id": str(brief.pk),
            "symbol": brief.company.symbol,
            "label": brief.direction_label,
            "horizon": brief.horizon,
            "confidence": brief.confidence,
            "band": brief.confidence_band,
            "as_of": brief.as_of_date.isoformat(),
            "reasoning": brief.reasoning,
            "risks": brief.risks,
            "mitigations": brief.mitigations,
        }

    def reply(self, conversation, user_text):
        organization = conversation.organization
        Message.objects.create(conversation=conversation, role=Message.Role.USER, content=user_text)
        briefs = self.context_briefs(user_text, organization)
        rendered = [self.render(b) for b in briefs]
        history = list(conversation.messages.order_by("-created_at")[:8])[::-1]
        context_block = "\n\n".join(
            f"[{r['symbol']} | as of {r['as_of']} | {r['label']} | confidence {r['confidence']:.2f}]\n"
            + "\n".join(f"- {x['statement']}" for x in r["reasoning"])
            + "\nRisks: "
            + "; ".join(f"{x['code']} (severity {x['severity']}): {x['statement']}" for x in r["risks"])
            for r in rendered
        )
        messages = [{"role": "system", "content": SYSTEM_PROMPT + "\n\nCONTEXT:\n" + (context_block or "No briefs available.")}]
        messages += [{"role": m.role, "content": m.content} for m in history]
        client = get_llm()
        started = time.perf_counter()
        try:
            text = client.chat(messages, rendered)
            backend = client.name
        except Exception as exc:
            logger.warning("LLM backend failed, using template: %s", exc)
            fallback = TemplateClient()
            text = fallback.chat(messages, rendered)
            backend = fallback.name
        text = sanitize_output(text).strip() + f"\n\n{SHORT_DISCLOSURE}"
        message = Message.objects.create(
            conversation=conversation,
            role=Message.Role.ASSISTANT,
            content=text,
            citations=[{"brief_id": r["id"], "symbol": r["symbol"], "as_of": r["as_of"]} for r in rendered],
            latency_ms=(time.perf_counter() - started) * 1000,
            backend=backend,
        )
        if not conversation.title:
            conversation.title = user_text[:80]
        conversation.save(update_fields=["title", "updated_at"])
        return message
