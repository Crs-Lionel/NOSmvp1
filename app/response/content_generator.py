"""Multi-Format Counter-Narrative Content Generator.

Produces 7 distinct content formats from a single narrative signal:

TEXT FORMATS (immediately deployable):
  social_post    — 280-char tweet/post, punchy, 1-2 hashtags
  thread         — 5-tweet thread (numbered), each ≤280 chars
  article        — 800-word long-form article with headline + body

CREATIVE BRIEFS (structured prompts for external AI tools):
  image_prompt   — DALL-E / Stable Diffusion prompt + alt text + caption
  audio_script   — ElevenLabs / TTS script, 60-90s read, with SSML hints
  video_script   — HeyGen / Runway script with scene directions + talking points

Each format is evaluated for quality (0–1) and persisted to content_formats table.
All generation failures are non-fatal — missing formats are noted in the return dict.

Usage:
    from app.response.content_generator import generate_all_formats
    result = generate_all_formats(narrative_id, label_raw, posts, risk_level)
    # result: {format_type: {"content": str, "quality": float, "id": int}}
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from app.config.llm_config import MODEL
from app.services.llm_service import (
    LLMUnavailableError,
    chat_completion,
    sanitize_untrusted_text,
    wrap_untrusted_content,
)
from app.services.logger import get_logger
from app.services.response_catalog import RESPONSE_ASSET_TAXONOMY
from app.services.response_policy import evaluate_generated_asset, resolve_tone_profile
from app.services.response_safety import analyze_response_asset
from app.storage.lineage_repository import OP_GENERATE, record_lineage
from app.storage.content_repository import (
    create_content_format,
    list_content_formats_for_narrative,
    list_pending_content_formats,
    update_latest_materialized_asset,
)

# Image and audio generation are optional — wire them in when API keys are
# configured, gracefully skip when they are not.
try:
    from app.services.image_service import generate_image
    _IMAGE_AVAILABLE = True
except ImportError:
    _IMAGE_AVAILABLE = False

try:
    from app.services.audio_service import generate_audio
    _AUDIO_AVAILABLE = True
except ImportError:
    _AUDIO_AVAILABLE = False

logger = get_logger("content_generator")

# ── Format definitions ────────────────────────────────────────────────────────

_FORMAT_PROMPTS: Dict[str, str] = {
    "short_post": (
        "Write a single ultra-compact social post countering this narrative.\n"
        "STRICT: <=140 characters. No more than 1 hashtag. Tone: factual, crisp, high-signal.\n"
        "Return only the post text."
    ),
    "social_post": (
        "Write a single social media post countering this narrative.\n"
        "STRICT: ≤280 characters. Include 1-2 hashtags. Tone: confident, factual.\n"
        "Return only the post text."
    ),
    "thread": (
        "Write a 5-tweet thread countering this narrative.\n"
        "Format each tweet as '1/ text', '2/ text', etc.\n"
        "Each tweet ≤280 characters. First tweet is the hook. Last tweet is the CTA.\n"
        "Return only the thread tweets, one per line."
    ),
    "statement": (
        "Write an official public statement responding to this narrative.\n"
        "Format:\n"
        "HEADLINE: short title\n"
        "STATEMENT: 2-3 concise paragraphs\n"
        "KEY FACTS: 3 bullet lines\n"
        "Tone: authoritative, factual, institution-safe, non-inflammatory."
    ),
    "article": (
        "Write an 800-word article countering this narrative.\n"
        "Include: a headline, 3-4 paragraphs of evidence-based rebuttal, a conclusion.\n"
        "Format: HEADLINE: [title]\\n\\n[body paragraphs].\n"
        "Tone: journalistic, factual, credible. No propaganda."
    ),
    "briefing": (
        "Write a concise internal briefing for analysts or executives countering this narrative.\n"
        "Format:\n"
        "HEADLINE: short briefing title\n"
        "SUMMARY: 2-3 sentence situational summary\n"
        "FACTS: 3 bullet lines with verifiable points\n"
        "ACTION: 2 bullet lines with immediate operator guidance\n"
        "Tone: factual, crisp, operational, non-propagandistic."
    ),
    "faq_sheet": (
        "Write a concise FAQ sheet that helps analysts, spokespersons, or operators answer recurring questions about this narrative.\n"
        "Format:\n"
        "HEADLINE: short title\n"
        "FAQ:\n"
        "- Q: question\n"
        "  A: concise factual answer\n"
        "Include 4-6 Q/A pairs. Tone: calm, factual, clarifying, non-combative."
    ),
    "image_prompt": (
        "Generate a DALL-E image generation prompt for a counter-narrative infographic.\n"
        "Return JSON with keys:\n"
        "  image_prompt: detailed visual prompt for DALL-E (describe the infographic)\n"
        "  alt_text: accessible description of the image\n"
        "  caption: 80-char social media caption to accompany the image\n"
        "  style: one of 'infographic', 'photograph', 'illustration'\n"
        "Return ONLY valid JSON."
    ),
    "audio_script": (
        "Write a spoken audio script to counter this narrative.\n"
        "Target: 60-90 seconds when read aloud at normal pace (~130 words/min → 130-195 words).\n"
        "Format:\n"
        "  [INTRO] opening line\n"
        "  [BODY] main rebuttal (2-3 paragraphs)\n"
        "  [OUTRO] closing statement + call to action\n"
        "Add [PAUSE] where a speaker should pause.\n"
        "Tone: authoritative news anchor. No jargon."
    ),
    "video_script": (
        "Write a spokesperson video script to counter this narrative.\n"
        "Return JSON with keys:\n"
        "  title: video title (≤60 chars)\n"
        "  duration_seconds: estimated duration\n"
        "  scenes: list of {scene_number, description, speaker_text, b_roll_suggestion}\n"
        "  key_messages: list of 3 core talking points\n"
        "  cta: call-to-action text for end card\n"
        "Return ONLY valid JSON."
    ),
}

_QUALITY_PROMPT = (
    "Rate this counter-narrative content on three dimensions (1-10 each):\n"
    "  factual_tone: Is it factual and credible?\n"
    "  clarity: Is it clear and easy to understand?\n"
    "  impact: Will it effectively counter the narrative?\n\n"
    "Content:\n{content}\n\n"
    "Return ONLY JSON: {{\"factual_tone\": N, \"clarity\": N, \"impact\": N}}"
)

_AB_VARIANT_HINTS = {
    "A": "Variant A: lead with direct factual rebuttal and immediate clarity.",
    "B": "Variant B: lead with contextual reframing and audience reassurance.",
}


# ── Core generation ────────────────────────────────────────────────────────────

def generate_all_formats(
    narrative_id: int,
    label_raw: str,
    posts: List[str],
    risk_level: str = "MEDIUM",
    response_id: Optional[int] = None,
    strategy_id: str = "rebuttal",
    mission_type: str | None = None,
) -> Dict[str, Any]:
    """Generate all 7 content formats for a narrative.

    Args:
        narrative_id:  generated_narratives.id
        label_raw:     Raw LLM label (JSON string or plain text)
        posts:         Sample posts from the cluster
        risk_level:    Risk tier (affects tone instructions)
        response_id:   generated_responses.id to link formats to (optional)

    Returns:
        Dict mapping format_type → {content, quality, char_count, word_count, id}
        Missing formats are absent from the dict (generation failure is non-fatal).
    """
    results: Dict[str, Any] = {}

    for fmt, fmt_prompt in _FORMAT_PROMPTS.items():
        try:
            context = _build_context(label_raw, posts, risk_level, narrative_id=narrative_id, format_type=fmt)
            content = _generate_format(context, fmt_prompt, fmt)
            if not content:
                continue
            quality = _score_content(content[:600])
            quality_eval = evaluate_generated_asset(
                content=content,
                format_type=fmt,
                quality_score=quality,
                mission_type=mission_type,
            )
            char_count = len(content)
            word_count = len(content.split())

            fmt_id = _persist_format(
                narrative_id=narrative_id,
                response_id=response_id or 0,
                format_type=fmt,
                content=content,
                word_count=word_count,
                char_count=char_count,
                quality_score=quality,
                strategy_id=strategy_id,
                generation_trace=_build_generation_trace(
                    narrative_id=narrative_id,
                    format_type=fmt,
                    label_raw=label_raw,
                    posts=posts,
                    strategy_id=strategy_id,
                    mission_type=mission_type,
                ),
                factual_review=_evaluate_factual_review(fmt, content, grounding_count=min(len(posts), 5)),
            )

            entry = {
                "content":    content,
                "quality":    quality,
                "quality_evaluation": quality_eval,
                "char_count": char_count,
                "word_count": word_count,
                "id":         fmt_id,
            }

            # ── Materialise image from the LLM-generated prompt ─────────────
            if fmt == "image_prompt" and _IMAGE_AVAILABLE:
                entry = _materialise_image(content, entry, narrative_id, response_id or 0)

            # ── Materialise audio from the LLM-generated script ─────────────
            if fmt == "audio_script" and _AUDIO_AVAILABLE:
                entry = _materialise_audio(content, entry, narrative_id, response_id or 0)

            results[fmt] = entry
            logger.info(
                "Format '%s' generated — quality=%.2f chars=%d id=%s",
                fmt, quality, char_count, fmt_id,
            )
        except Exception as exc:
            logger.warning("Format '%s' generation failed (non-fatal): %s", fmt, exc)

    logger.info(
        "Content generation complete — %d/%d formats produced for narrative %s",
        len(results), len(_FORMAT_PROMPTS), narrative_id,
    )
    return results


def generate_format(
    narrative_id: int,
    label_raw: str,
    posts: List[str],
    format_type: str,
    risk_level: str = "MEDIUM",
    response_id: Optional[int] = None,
    strategy_id: str = "rebuttal",
    mission_type: str | None = None,
) -> Optional[Dict[str, Any]]:
    """Generate a single format. Used for regeneration via API."""
    if format_type not in _FORMAT_PROMPTS:
        raise ValueError(f"Unknown format '{format_type}'. Valid: {list(_FORMAT_PROMPTS)}")
    context = _build_context(label_raw, posts, risk_level, narrative_id=narrative_id, format_type=format_type)
    fmt_prompt = _FORMAT_PROMPTS[format_type]
    content = _generate_format(context, fmt_prompt, format_type)
    if not content:
        return None
    quality = _score_content(content[:600])
    quality_eval = evaluate_generated_asset(
        content=content,
        format_type=format_type,
        quality_score=quality,
        mission_type=mission_type,
    )
    char_count = len(content)
    word_count = len(content.split())
    fmt_id = _persist_format(
        narrative_id=narrative_id,
        response_id=response_id or 0,
        format_type=format_type,
        content=content,
        word_count=word_count,
        char_count=char_count,
        quality_score=quality,
        strategy_id=strategy_id,
        generation_trace=_build_generation_trace(
            narrative_id=narrative_id,
            format_type=format_type,
            label_raw=label_raw,
            posts=posts,
            strategy_id=strategy_id,
            mission_type=mission_type,
        ),
        factual_review=_evaluate_factual_review(format_type, content, grounding_count=min(len(posts), 5)),
    )
    return {"content": content, "quality": quality, "quality_evaluation": quality_eval, "char_count": char_count,
            "word_count": word_count, "id": fmt_id}


def generate_ab_variants(
    narrative_id: int,
    label_raw: str,
    posts: List[str],
    format_type: str,
    risk_level: str = "MEDIUM",
    response_id: Optional[int] = None,
    mission_type: str | None = None,
) -> Dict[str, Any]:
    variants: Dict[str, Any] = {}
    fmt_prompt = _FORMAT_PROMPTS.get(format_type)
    if not fmt_prompt:
        raise ValueError(f"Unknown format '{format_type}'. Valid: {list(_FORMAT_PROMPTS)}")

    for variant_id, hint in _AB_VARIANT_HINTS.items():
        context = _build_context(
            label_raw,
            posts,
            risk_level,
            narrative_id=narrative_id,
            format_type=format_type,
            mission_type=mission_type,
        )
        content = _generate_format(
            context,
            f"{fmt_prompt}\n\nA/B TEST VARIANT INSTRUCTION:\n{hint}",
            f"{format_type}_{variant_id}",
        )
        if not content:
            continue
        quality = _score_content(content[:600])
        quality_eval = evaluate_generated_asset(
            content=content,
            format_type=format_type,
            quality_score=quality,
            mission_type=mission_type,
        )
        char_count = len(content)
        word_count = len(content.split())
        fmt_id = _persist_format(
            narrative_id=narrative_id,
            response_id=response_id or 0,
            format_type=format_type,
            content=content,
            word_count=word_count,
            char_count=char_count,
            quality_score=quality,
            strategy_id=f"ab_variant_{variant_id.lower()}",
            generation_trace=_build_generation_trace(
                narrative_id=narrative_id,
                format_type=format_type,
                label_raw=label_raw,
                posts=posts,
                strategy_id=f"ab_variant_{variant_id.lower()}",
                mission_type=mission_type,
            ),
            factual_review=_evaluate_factual_review(format_type, content, grounding_count=min(len(posts), 5)),
        )
        variants[variant_id] = {
            "content": content,
            "quality": quality,
            "quality_evaluation": quality_eval,
            "char_count": char_count,
            "word_count": word_count,
            "id": fmt_id,
            "variant_hint": hint,
        }
    return variants


def get_supported_formats() -> List[Dict[str, Any]]:
    return [
        {"format_type": format_type, **metadata}
        for format_type, metadata in RESPONSE_ASSET_TAXONOMY.items()
        if format_type in _FORMAT_PROMPTS
    ]


def get_formats_for_narrative(narrative_id: int) -> List[Dict[str, Any]]:
    """Return all generated content formats for a narrative."""
    try:
        return list_content_formats_for_narrative(narrative_id)
    except Exception as exc:
        logger.debug("Format fetch failed: %s", exc)
        return []


def get_pending_formats(limit: int = 50) -> List[Dict[str, Any]]:
    """Return content formats awaiting approval."""
    try:
        return list_pending_content_formats(limit)
    except Exception as exc:
        logger.debug("Pending formats fetch failed: %s", exc)
        return []


# ── Internal helpers ──────────────────────────────────────────────────────────

def _build_context(
    label_raw: str,
    posts: List[str],
    risk_level: str,
    narrative_id: Optional[int] = None,
    format_type: Optional[str] = None,
    mission_type: Optional[str] = None,
) -> str:
    """Build the shared context block prepended to every format prompt.

    If narrative_id is provided, checks prompt_framing_hints for winning
    A/B framing from past tests and injects it as a guidance hint.
    """
    # Parse label JSON
    try:
        cleaned = re.sub(r"```(?:json)?|```", "", label_raw).strip()
        parsed = json.loads(cleaned)
        title = parsed.get("narrative_title", "")
        desc = parsed.get("narrative_description", "")
        label_summary = (
            f"{sanitize_untrusted_text(title)} — {sanitize_untrusted_text(desc)}"
        ).strip(" —")
        recommended_action = sanitize_untrusted_text(parsed.get("recommended_action", "counter"))
        risk_factors = [sanitize_untrusted_text(f) for f in parsed.get("risk_factors", [])]
    except Exception:
        label_summary = sanitize_untrusted_text(label_raw[:300])
        recommended_action = "counter"
        risk_factors = []

    sample = wrap_untrusted_content("\n".join(f"  • {p}" for p in posts[:5] if p))
    factors_text = "\n".join(f"  - {f}" for f in risk_factors[:5]) if risk_factors else "  - (none listed)"

    context = (
        f"NARRATIVE INTELLIGENCE BRIEF\n"
        f"Risk Level: {risk_level}\n"
        f"Narrative: {label_summary}\n"
        f"Risk Factors:\n{factors_text}\n\n"
        f"Sample posts from the wild:\n{sample}\n\n"
        f"Recommended Action: {recommended_action}\n"
    )
    tone_profile = resolve_tone_profile(mission_type)
    context += (
        f"\nTONE POLICY PROFILE\n"
        f"Mission Type: {tone_profile['mission_type']}\n"
        f"Tone: {tone_profile['tone']}\n"
        f"Style Guidance: {tone_profile['style_guidance']}\n"
    )

    # Inject A/B winning framing hints if available
    if narrative_id:
        try:
            from app.services.ab_testing import get_framing_hints
            hints = get_framing_hints(narrative_id, format_type)
            if hints:
                hint_lines = "\n".join(f"  • {h['framing_hint']}" for h in hints[:3])
                context += (
                    f"\nFRAMING GUIDANCE (from past successful A/B tests — "
                    f"use these angles as inspiration):\n{hint_lines}\n"
                )
        except Exception:
            pass  # Never let hint injection break generation

    return context


def _generate_format(context: str, fmt_prompt: str, fmt: str) -> Optional[str]:
    """Call LLM and return generated content for a single format."""
    full_prompt = (
        f"{context}\n"
        f"---\n"
        f"TASK:\n{fmt_prompt}\n"
    )
    try:
        result = chat_completion(full_prompt, model=MODEL)
        return result.strip() if result else None
    except LLMUnavailableError:
        logger.debug("LLM unavailable for format %s", fmt)
        return None
    except Exception as exc:
        logger.debug("LLM call failed for format %s: %s", fmt, exc)
        return None


def _score_content(content: str) -> float:
    """Score content quality 0-1. Returns 0.5 on any failure."""
    try:
        raw = chat_completion(
            _QUALITY_PROMPT.format(content=wrap_untrusted_content(content)),
            model=MODEL,
        )
        cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
        scores = json.loads(cleaned)
        total = sum(float(scores.get(k, 5)) for k in ("factual_tone", "clarity", "impact"))
        return round(total / 30.0, 4)
    except Exception:
        return 0.5


def _materialise_image(
    image_prompt_json: str,
    entry: dict,
    narrative_id: int,
    response_id: int,
) -> dict:
    """Call image_service to generate an actual image from the LLM prompt JSON.

    Updates the content_formats row with the image URL, model, and cost.
    Adds 'image_url', 'image_model', 'image_cost_usd' to the returned entry.
    Non-fatal — if generation fails, returns the original entry unchanged.
    """
    try:
        import json as _json
        import re as _re
        cleaned = _re.sub(r"```(?:json)?|```", "", image_prompt_json).strip()
        parsed = _json.loads(cleaned)
        prompt_text = parsed.get("image_prompt", cleaned)
        style = parsed.get("style", "infographic")
    except Exception:
        prompt_text = image_prompt_json[:1000]
        style = "infographic"

    try:
        result = generate_image(prompt_text, style=style)
        if result.success:
            try:
                update_latest_materialized_asset(
                    narrative_id=narrative_id,
                    format_type="image_prompt",
                    fields={
                        "image_url": result.image_url[:2000],
                        "image_model": result.model,
                        "image_cost_usd": result.cost_usd,
                    },
                )
            except Exception:
                pass

            entry["image_url"] = result.image_url
            entry["image_model"] = result.model
            entry["image_cost_usd"] = result.cost_usd
            logger.info("Image generated: model=%s cost=$%.4f", result.model, result.cost_usd)
        else:
            logger.debug("Image generation skipped: %s", result.error)
    except Exception as exc:
        logger.debug("Image materialisation failed (non-fatal): %s", exc)

    return entry


def _materialise_audio(
    audio_script: str,
    entry: dict,
    narrative_id: int,
    response_id: int,
) -> dict:
    """Call audio_service to generate an actual MP3 from the LLM script.

    Updates the content_formats row with the audio path and cost.
    Adds 'audio_url', 'audio_model', 'audio_cost_usd', 'duration_seconds' to entry.
    Non-fatal — returns original entry on any failure.
    """
    try:
        filename = f"narrative_{narrative_id}_response_{response_id}.mp3"
        result = generate_audio(audio_script, output_filename=filename)
        if result.success:
            try:
                update_latest_materialized_asset(
                    narrative_id=narrative_id,
                    format_type="audio_script",
                    fields={
                        "audio_url": result.audio_url,
                        "audio_model": result.model,
                        "audio_cost_usd": result.cost_usd,
                        "audio_duration_seconds": result.duration_seconds,
                    },
                )
            except Exception:
                pass

            entry["audio_url"] = result.audio_url
            entry["audio_model"] = result.model
            entry["audio_cost_usd"] = result.cost_usd
            entry["duration_seconds"] = result.duration_seconds
            logger.info(
                "Audio generated: model=%s duration=%.0fs cost=$%.4f",
                result.model, result.duration_seconds, result.cost_usd,
            )
        else:
            logger.debug("Audio generation skipped: %s", result.error)
    except Exception as exc:
        logger.debug("Audio materialisation failed (non-fatal): %s", exc)

    return entry


def _persist_format(
    narrative_id: int,
    response_id: int,
    format_type: str,
    content: str,
    word_count: int,
    char_count: int,
    quality_score: float,
    strategy_id: str = "rebuttal",
    generation_trace: Optional[Dict[str, Any]] = None,
    factual_review: Optional[Dict[str, str]] = None,
) -> Optional[int]:
    """Insert a content_formats row. Returns inserted ID."""
    try:
        format_id = create_content_format(
            narrative_id=narrative_id,
            response_id=response_id,
            format_type=format_type,
            content=content,
            word_count=word_count,
            char_count=char_count,
            quality_score=quality_score,
            generation_trace_json=json.dumps(generation_trace or {}),
            factual_review_status=(factual_review or {}).get("status", "PENDING_REVIEW"),
            factual_review_notes=(factual_review or {}).get("notes", ""),
            strategy_id=strategy_id,
        )
        if format_id is not None:
            record_lineage(
                source_type="narrative",
                source_id=str(narrative_id),
                target_type="content_format",
                target_id=str(format_id),
                operation=OP_GENERATE,
                metadata={
                    "response_id": response_id,
                    "format_type": format_type,
                    "strategy_id": strategy_id,
                },
            )
            record_lineage(
                source_type="response",
                source_id=str(response_id),
                target_type="content_format",
                target_id=str(format_id),
                operation=OP_GENERATE,
                metadata={
                    "narrative_id": narrative_id,
                    "format_type": format_type,
                },
            )
        return format_id
    except Exception as exc:
        logger.debug("Format persist failed: %s", exc)
        return None


def _build_generation_trace(
    *,
    narrative_id: int,
    format_type: str,
    label_raw: str,
    posts: List[str],
    strategy_id: str,
    mission_type: str | None = None,
) -> Dict[str, Any]:
    grounding_count = min(len(posts), 5)
    safety = analyze_response_asset(label_raw, format_type, grounding_count=grounding_count)
    tone_profile = resolve_tone_profile(mission_type)
    return {
        "format_type": format_type,
        "strategy_id": strategy_id,
        "mission_type": tone_profile["mission_type"],
        "tone_profile_id": tone_profile["profile_id"],
        "model": MODEL,
        "prompt_lineage": "content_generator._FORMAT_PROMPTS",
        "source_grounding": {
            "narrative_id": narrative_id,
            "post_sample_count": grounding_count,
            "label_present": bool(str(label_raw or "").strip()),
        },
        "reviewer_status": "pending_human_review",
        "safety_status": safety["status"],
        "safety_warnings": safety["warnings"],
        "hallucination_risk": safety["hallucination_risk"],
    }


def _evaluate_factual_review(format_type: str, content: str, grounding_count: int = 0) -> Dict[str, str]:
    safety = analyze_response_asset(content, format_type, grounding_count=grounding_count)
    return {
        "status": safety["status"] if safety["status"] != "CLEAR_FOR_ANALYST_REVIEW" else "READY_FOR_REVIEW",
        "notes": safety["notes"],
    }
