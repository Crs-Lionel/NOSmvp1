"""Stable NTI result models shared across scoring, persistence, and tests."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, List


@dataclass
class NTIDriver:
    signal: str
    raw_value: Any
    normalized: float
    weight: float
    contribution: float
    confidence: float
    description: str


@dataclass
class NTIResult:
    nti: float
    confidence: float
    tier: str
    drivers: List[NTIDriver]
    missing_signals: List[str]
    weight_set_name: str
    computed_at: datetime

    def to_dict(self) -> Dict[str, Any]:
        return {
            "nti": round(self.nti, 2),
            "confidence": round(self.confidence, 3),
            "tier": self.tier,
            "drivers": [asdict(d) for d in self.drivers],
            "missing_signals": self.missing_signals,
            "weight_set_name": self.weight_set_name,
            "computed_at": self.computed_at.isoformat(),
        }
