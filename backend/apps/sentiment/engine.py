import logging
import re
import threading
from abc import ABC, abstractmethod
from typing import NamedTuple

from django.conf import settings

logger = logging.getLogger(__name__)


class SentimentResult(NamedTuple):
    label: str
    positive: float
    neutral: float
    negative: float


class BaseEngine(ABC):
    name = "base"

    @abstractmethod
    def score_batch(self, texts):
        ...


class FinBertEngine(BaseEngine):
    _lock = threading.Lock()

    def __init__(self):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        cfg = settings.ARVIA
        self.name = cfg["SENTIMENT_MODEL"]
        self.torch = torch
        self.batch_size = cfg["SENTIMENT_BATCH"]
        self.max_length = cfg["SENTIMENT_MAX_LEN"]
        self.device = torch.device(cfg["DEVICE"])
        self.tokenizer = AutoTokenizer.from_pretrained(self.name)
        model = AutoModelForSequenceClassification.from_pretrained(self.name)
        model.eval()
        if cfg["SENTIMENT_QUANTIZE"] and self.device.type == "cpu":
            model = torch.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8)
        self.model = model.to(self.device)
        self.labels = [str(v).lower() for _, v in sorted(model.config.id2label.items())]

    def score_batch(self, texts):
        results = []
        for start in range(0, len(texts), self.batch_size):
            chunk = texts[start : start + self.batch_size]
            encoded = self.tokenizer(
                chunk, padding=True, truncation=True, max_length=self.max_length, return_tensors="pt"
            ).to(self.device)
            with self.torch.inference_mode():
                logits = self.model(**encoded).logits
            probs = self.torch.softmax(logits, dim=-1).cpu().numpy()
            for row in probs:
                mapping = dict(zip(self.labels, row.tolist()))
                pos, neu, neg = mapping.get("positive", 0.0), mapping.get("neutral", 0.0), mapping.get("negative", 0.0)
                label = max((("positive", pos), ("neutral", neu), ("negative", neg)), key=lambda p: p[1])[0]
                results.append(SentimentResult(label, pos, neu, neg))
        return results


class LexiconEngine(BaseEngine):
    name = "lexicon-v1"
    POSITIVE = {
        "beat", "beats", "surge", "surges", "rally", "gain", "gains", "growth", "record", "upgrade", "upgraded",
        "profit", "profits", "strong", "outperform", "expands", "expansion", "wins", "win", "boost", "rises", "rise",
        "higher", "bullish", "approval", "approved", "dividend", "buyback",
    }
    NEGATIVE = {
        "miss", "misses", "plunge", "plunges", "fall", "falls", "loss", "losses", "downgrade", "downgraded", "weak",
        "cut", "cuts", "probe", "fraud", "lawsuit", "decline", "declines", "lower", "bearish", "slump", "default",
        "penalty", "fine", "recall", "warning", "layoffs", "guidance cut",
    }

    def score_batch(self, texts):
        results = []
        for text in texts:
            tokens = re.findall(r"[a-z]+", text.lower())
            pos = sum(t in self.POSITIVE for t in tokens)
            neg = sum(t in self.NEGATIVE for t in tokens)
            if "guidance cut" in text.lower():
                neg += 1
            total = pos + neg
            if total == 0:
                results.append(SentimentResult("neutral", 0.1, 0.8, 0.1))
                continue
            p = 0.1 + 0.8 * pos / total
            n = 0.1 + 0.8 * neg / total
            neutral = max(0.05, 1 - p - n + 0.1)
            norm = p + n + neutral
            p, n, neutral = p / norm, n / norm, neutral / norm
            label = "positive" if p > n and p > neutral else "negative" if n > p and n > neutral else "neutral"
            results.append(SentimentResult(label, p, neutral, n))
        return results


_engine = None
_engine_lock = threading.Lock()


def get_engine():
    global _engine
    if _engine is not None:
        return _engine
    with _engine_lock:
        if _engine is not None:
            return _engine
        backend = settings.ARVIA["SENTIMENT_BACKEND"]
        if backend in {"finbert", "auto"}:
            try:
                _engine = FinBertEngine()
                return _engine
            except Exception as exc:
                logger.warning("FinBERT unavailable, falling back to lexicon engine: %s", exc)
                if backend == "finbert":
                    raise
        _engine = LexiconEngine()
        return _engine
