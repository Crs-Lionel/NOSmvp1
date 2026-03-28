"""Pydantic schema for LLM narrative classifier output.

Every LLM response goes through ClassifierOutput.parse() before any
database write. Malformed or hallucinated JSON is caught here, dead-lettered,
and never stored as corrupt analysis data.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


_SENTIMENT = Literal["positive", "neutral", "negative"]
_NARRATIVE_TYPE = Literal["discussion", "criticism", "propaganda", "misinformation", "hostility"]
_TARGET_ENTITY = Literal["person", "government", "military", "society", "economy", "unknown"]
_RISK_SCORE = Literal["low", "medium", "high"]

# Regex to extract the first JSON object from surrounding prose/markdown
_JSON_BLOCK_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)


class ClassifierOutput(BaseModel):
    sentiment: _SENTIMENT
    narrative_type: _NARRATIVE_TYPE
    target_entity: _TARGET_ENTITY
    risk_score: _RISK_SCORE
    summary: str = Field(min_length=1, max_length=500)

    @field_validator("sentiment", "narrative_type", "target_entity", "risk_score", mode="before")
    @classmethod
    def lowercase_enum(cls, v):
        return str(v).strip().lower() if v is not None else v

    @field_validator("summary", mode="before")
    @classmethod
    def clean_summary(cls, v):
        if v is None:
            return ""
        return " ".join(str(v).split())[:500]

    @model_validator(mode="before")
    @classmethod
    def reject_extra_keys(cls, data):
        """Warn but don't fail on extra keys — LLMs occasionally add extras."""
        allowed = {"sentiment", "narrative_type", "target_entity", "risk_score", "summary"}
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if k in allowed}
        return data

    # ── Public factory ────────────────────────────────────────────────────────

    @classmethod
    def parse(cls, raw: str) -> "ClassifierOutput":
        """Parse a raw LLM string into a validated ClassifierOutput.

        Tries strict JSON first, then extracts the first JSON object from
        markdown/prose wrappers. Raises ValueError on unrecoverable input.
        """
        raw = raw.strip()

        # 1. Try direct JSON parse
        try:
            return cls.model_validate(json.loads(raw))
        except (json.JSONDecodeError, ValueError):
            pass

        # 2. Strip markdown code fences and retry
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.DOTALL).strip()
        try:
            return cls.model_validate(json.loads(stripped))
        except (json.JSONDecodeError, ValueError):
            pass

        # 3. Extract first {...} block from prose
        match = _JSON_BLOCK_RE.search(raw)
        if match:
            try:
                return cls.model_validate(json.loads(match.group()))
            except (json.JSONDecodeError, ValueError):
                pass

        raise ValueError(f"Could not parse classifier output: {raw[:200]!r}")

    def to_json(self) -> str:
        """Serialize back to a canonical JSON string for storage."""
        return self.model_dump_json()
