from __future__ import annotations

import time

from app.config.llm_config import MODEL
from app.config.settings import get_settings
from app.schemas.classifier import ClassifierOutput
from app.storage.database import update_event_analysis, update_legacy_narrative_analysis
from app.storage.narrative_repository import get_unclassified_activity
from app.services.llm_service import (
    LLMUnavailableError,
    chat_completion,
    sanitize_untrusted_text,
    wrap_untrusted_content,
)
from app.services.logger import get_logger


logger = get_logger("narrative_detector")


def classify_narratives(
    *,
    limit: int = 20,
    model: str = MODEL,
    max_runtime_seconds: float | None = None,
    client_context: str | None = None,
) -> dict[str, int]:
    """Classify unanalyzed narrative events using an LLM.

    Args:
        limit:              Max records to classify per call.
        model:              LLM model identifier.
        max_runtime_seconds: Hard time cap; stops early if reached.
        client_context:     Subject of analysis, e.g. "India", "US Elections 2024".
                            Defaults to the NARRATIVE_CONTEXT setting.
    """
    context = client_context or get_settings().narrative_context
    rows, _ = get_unclassified_activity(limit=limit)

    if len(rows) == 0:
        logger.info("No narratives to classify")
        return {"processed": 0, "updated": 0, "failed": 0}

    started = time.monotonic()
    processed = updated = failed = 0

    for _, row in rows.iterrows():
        if max_runtime_seconds is not None and (time.monotonic() - started) >= max_runtime_seconds:
            logger.info(
                "Classification time budget reached after %d processed records",
                processed,
            )
            break

        record_id = row["record_id"]
        storage_table = row["storage_table"]
        text = row["content"]
        safe_context = sanitize_untrusted_text(context)
        safe_text = wrap_untrusted_content(text)
        processed += 1

        logger.info("Analyzing %s record %s", storage_table, record_id)

        prompt = f"""
You are a geopolitical narrative analysis system.

Analyze the following text in the context of: {safe_context}

Return STRICT JSON with exactly these fields and no others:
{{
  "sentiment": "positive" | "neutral" | "negative",
  "narrative_type": "discussion" | "criticism" | "propaganda" | "misinformation" | "hostility",
  "target_entity": "person" | "government" | "military" | "society" | "economy" | "unknown",
  "risk_score": "low" | "medium" | "high",
  "summary": "<short explanation under 200 characters>"
}}

TEXT:
{safe_text}
"""

        try:
            raw = chat_completion(prompt, model=model)

            try:
                validated = ClassifierOutput.parse(raw)
            except ValueError as parse_exc:
                failed += 1
                logger.warning(
                    "Classifier output invalid for %s id=%s — dead-lettering. Error: %s",
                    storage_table,
                    record_id,
                    parse_exc,
                )
                _dead_letter(storage_table, record_id, raw, str(parse_exc))
                continue

            canonical = validated.to_json()
            if storage_table == "narratives":
                update_legacy_narrative_analysis(record_id, canonical)
            else:
                update_event_analysis(record_id, canonical)
            updated += 1

        except LLMUnavailableError as exc:
            logger.warning(
                "Narrative classification degraded: %s. Skipping remaining classifications for this run.",
                exc,
            )
            break
        except Exception:
            failed += 1
            logger.exception(
                "Narrative classification failed for %s id=%s",
                storage_table,
                record_id,
            )

    return {"processed": processed, "updated": updated, "failed": failed}


def _dead_letter(storage_table: str, record_id: str, raw_output: str, error: str) -> None:
    """Write a failed classification to the dead-letter queue for later triage."""
    try:
        from app.storage.dead_letter_repository import record_dead_letter
        record_dead_letter(
            queue_name="classifier",
            stage="narrative_detector",
            payload={
                "storage_table": storage_table,
                "record_id": str(record_id),
                "raw_output": raw_output[:2000],
            },
            error_message=error[:500],
        )
    except Exception:
        logger.debug("Dead-letter write failed for %s id=%s", storage_table, record_id)
