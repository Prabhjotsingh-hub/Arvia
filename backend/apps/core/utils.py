import hashlib
import json
import math
from datetime import date, datetime, time as dtime

from django.utils import timezone


def clamp(value, low=-1.0, high=1.0):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 0.0
    return max(low, min(high, float(value)))


def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-x))


def end_of_day(day: date) -> datetime:
    return timezone.make_aware(datetime.combine(day, dtime.max))


def canonical_hash(payload) -> str:
    blob = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def safe_float(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(number) or math.isinf(number) else number
