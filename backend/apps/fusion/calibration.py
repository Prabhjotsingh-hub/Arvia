import numpy as np


class Calibrator:
    def __init__(self, bins=None):
        self.bins = sorted(bins or [], key=lambda b: b["raw"])
        if self.bins:
            self.x = np.array([b["raw"] for b in self.bins], dtype=float)
            observed = np.array([b["observed"] for b in self.bins], dtype=float)
            self.y = np.maximum.accumulate(observed)
        else:
            self.x = self.y = None

    @classmethod
    def identity(cls):
        return cls([])

    @classmethod
    def load(cls):
        from apps.fusion.models import CalibrationProfile

        profile = CalibrationProfile.objects.filter(is_active=True).order_by("-created_at").first()
        return cls(profile.bins if profile else [])

    def __call__(self, raw):
        if self.x is None or len(self.x) < 2:
            return float(raw)
        return float(np.interp(raw, self.x, self.y))
