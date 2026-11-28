import logging
from abc import ABC, abstractmethod

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are Hana, a research assistant embedded in ARVIA, a decision-support platform used by licensed analysts. "
    "Answer only from the research briefs supplied in the context. Describe directional views, confidence, reasoning, "
    "and risks in neutral analytical language. Never tell the user to buy, sell, or hold anything, never give price "
    "instructions, and never claim to be a registered adviser. If the context lacks the answer, say so plainly."
)


class LLMClient(ABC):
    name = "base"

    @abstractmethod
    def chat(self, messages, briefs):
        ...


class OllamaClient(LLMClient):
    name = "ollama"

    def chat(self, messages, briefs):
        cfg = settings.ARVIA["LLM"]
        response = requests.post(
            f"{cfg['URL']}/api/chat",
            json={"model": cfg["MODEL"], "messages": messages, "stream": False, "options": {"temperature": 0.2}},
            timeout=cfg["TIMEOUT"],
        )
        response.raise_for_status()
        return response.json()["message"]["content"]


class TemplateClient(LLMClient):
    name = "template"

    def chat(self, messages, briefs):
        if not briefs:
            return "I could not find a current research brief that matches your question. Try naming a company in your watchlist."
        lines = []
        for brief in briefs:
            top = ", ".join(r["code"].replace("_", " ").lower() for r in brief["risks"][:2]) or "none flagged"
            lines.append(
                f"{brief['symbol']}: {brief['label'].lower()} view over {brief['horizon']} trading days with "
                f"{brief['confidence']:.0%} calibrated confidence ({brief['band'].lower()}). "
                f"Main flagged risks: {top}. Key reasoning: {brief['reasoning'][0]['statement']}"
            )
        return "\n\n".join(lines)


def get_llm():
    backend = settings.ARVIA["LLM"]["BACKEND"]
    if backend == "ollama":
        return OllamaClient()
    return TemplateClient()
