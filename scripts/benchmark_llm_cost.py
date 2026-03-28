"""
LLM Cost Benchmark for Narrative OS.

Runs real LLM calls for the three main use cases and reports:
  - Token counts (prompt + completion)
  - Estimated cost in USD
  - Latency per call

This establishes unit economics: cost per narrative processed end-to-end.

Usage:
    python scripts/benchmark_llm_cost.py
    python scripts/benchmark_llm_cost.py --runs 5       # more samples
    python scripts/benchmark_llm_cost.py --dry-run      # estimate only, no real API calls

Output: logs/llm_cost_benchmark.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# ── OpenRouter pricing (USD per 1M tokens) ────────────────────────────────────
# Source: https://openrouter.ai/models  (update these when pricing changes)
MODEL_PRICING: dict[str, dict[str, float]] = {
    "qwen/qwen-2.5-7b-instruct": {"input": 0.07, "output": 0.14},
    "openai/gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "openai/gpt-4o": {"input": 5.00, "output": 15.00},
    "anthropic/claude-3-haiku": {"input": 0.25, "output": 1.25},
    "anthropic/claude-3.5-sonnet": {"input": 3.00, "output": 15.00},
    "google/gemini-flash-1.5": {"input": 0.075, "output": 0.30},
}

SAMPLE_NARRATIVE_TEXT = (
    "A coordinated disinformation campaign is spreading false claims that the "
    "government is poisoning water supplies in rural areas. The narrative first "
    "appeared on Telegram channels at 03:00 UTC and has since been amplified by "
    "multiple Twitter accounts posting identical text at near-simultaneous intervals. "
    "The claim is scientifically false — water quality reports from the past 30 days "
    "show all tested sites within WHO safe limits. Estimated reach: 120,000 accounts."
)

PROMPTS = {
    "narrative_detection": (
        f"Analyze the following narrative and identify: (1) the core claim being made, "
        f"(2) the likely intent (disinformation / misinfo / organic concern), "
        f"(3) the target audience, (4) three key amplification vectors.\n\n"
        f"Narrative: {SAMPLE_NARRATIVE_TEXT}\n\nProvide a structured JSON response."
    ),
    "analyst_brief": (
        f"Generate a professional analyst brief for the following narrative.\n\n"
        f"Include: executive summary (2 sentences), threat assessment (CRITICAL/HIGH/MEDIUM/LOW "
        f"with justification), key actors identified, spread pattern, recommended immediate "
        f"actions, and recommended counter-narrative angle.\n\n"
        f"Narrative: {SAMPLE_NARRATIVE_TEXT}\n\nFormat as a structured JSON response."
    ),
    "counter_narrative_generation": (
        f"Generate counter-narrative content for the following hostile narrative.\n\n"
        f"Produce: (1) a Twitter/X post (max 280 chars), (2) a WhatsApp message "
        f"(max 150 chars), (3) an article opening paragraph (150 words), "
        f"(4) a talking-points list (5 bullets for press briefing).\n\n"
        f"The counter-narrative must be factual, authoritative, and non-inflammatory.\n\n"
        f"Hostile narrative: {SAMPLE_NARRATIVE_TEXT}\n\nFormat as JSON with keys: "
        f"twitter_post, whatsapp_message, article_opening, talking_points."
    ),
}


@dataclass
class CallResult:
    use_case: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: float
    cost_usd: float
    success: bool
    error: str = ""


@dataclass
class BenchmarkReport:
    generated_at: str
    model: str
    runs_per_use_case: int
    results: list
    summary: dict
    unit_economics: dict


def _estimate_cost(prompt_tokens: int, completion_tokens: int, model: str) -> float:
    pricing = MODEL_PRICING.get(model, {"input": 0.10, "output": 0.20})
    cost = (prompt_tokens / 1_000_000) * pricing["input"]
    cost += (completion_tokens / 1_000_000) * pricing["output"]
    return round(cost, 8)


def _run_call(use_case: str, prompt: str, model: str, dry_run: bool) -> CallResult:
    if dry_run:
        # Estimate token count from character count (~4 chars per token)
        prompt_tok = len(prompt) // 4
        completion_tok = 350
        total_tok = prompt_tok + completion_tok
        cost = _estimate_cost(prompt_tok, completion_tok, model)
        return CallResult(
            use_case=use_case,
            model=model,
            prompt_tokens=prompt_tok,
            completion_tokens=completion_tok,
            total_tokens=total_tok,
            latency_ms=0.0,
            cost_usd=cost,
            success=True,
            error="[dry-run: estimated]",
        )

    from app.services.llm_service import chat_completion_with_usage, LLMUnavailableError

    t0 = time.perf_counter()
    try:
        _, usage = chat_completion_with_usage(prompt, model=model)
        latency = (time.perf_counter() - t0) * 1000
        cost = _estimate_cost(usage["prompt_tokens"], usage["completion_tokens"], model)
        return CallResult(
            use_case=use_case,
            model=model,
            prompt_tokens=usage["prompt_tokens"],
            completion_tokens=usage["completion_tokens"],
            total_tokens=usage["total_tokens"],
            latency_ms=round(latency, 1),
            cost_usd=cost,
            success=True,
        )
    except LLMUnavailableError as exc:
        latency = (time.perf_counter() - t0) * 1000
        return CallResult(
            use_case=use_case,
            model=model,
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            latency_ms=round(latency, 1),
            cost_usd=0.0,
            success=False,
            error=str(exc),
        )


def _compute_summary(results: list[CallResult]) -> tuple[dict, dict]:
    by_use_case: dict[str, list[CallResult]] = {}
    for r in results:
        by_use_case.setdefault(r.use_case, []).append(r)

    summary = {}
    for uc, uc_results in by_use_case.items():
        successful = [r for r in uc_results if r.success]
        if not successful:
            summary[uc] = {"error": "all calls failed"}
            continue
        avg_tokens = sum(r.total_tokens for r in successful) / len(successful)
        avg_cost = sum(r.cost_usd for r in successful) / len(successful)
        avg_latency = sum(r.latency_ms for r in successful) / len(successful)
        summary[uc] = {
            "avg_total_tokens": round(avg_tokens),
            "avg_cost_usd": round(avg_cost, 6),
            "avg_latency_ms": round(avg_latency, 1),
            "successful_runs": len(successful),
            "failed_runs": len(uc_results) - len(successful),
        }

    # Unit economics: cost for one complete narrative workflow
    detection_cost = summary.get("narrative_detection", {}).get("avg_cost_usd", 0)
    brief_cost = summary.get("analyst_brief", {}).get("avg_cost_usd", 0)
    counter_cost = summary.get("counter_narrative_generation", {}).get("avg_cost_usd", 0)
    total_per_narrative = detection_cost + brief_cost + counter_cost

    unit_economics = {
        "cost_per_narrative_detection_usd": detection_cost,
        "cost_per_analyst_brief_usd": brief_cost,
        "cost_per_counter_narrative_set_usd": counter_cost,
        "total_cost_per_narrative_workflow_usd": round(total_per_narrative, 6),
        "narratives_per_dollar": round(1 / total_per_narrative, 0) if total_per_narrative > 0 else 0,
        "monthly_cost_at_500_narratives_usd": round(total_per_narrative * 500 * 30, 2),
        "monthly_cost_at_2000_narratives_usd": round(total_per_narrative * 2000 * 30, 2),
        "pricing_note": (
            "LLM is one cost component. Add storage, compute, and API costs "
            "for full COGS. Target gross margin: 70%+ at Professional tier ($15,000/mo)."
        ),
    }

    return summary, unit_economics


def run_benchmark(model: str, runs: int, dry_run: bool) -> BenchmarkReport:
    print(f"\nNarrative OS — LLM Cost Benchmark")
    print(f"  Model     : {model}")
    print(f"  Runs/case : {runs}")
    print(f"  Dry run   : {dry_run}")
    print(f"  Use cases : {list(PROMPTS.keys())}\n")

    all_results: list[CallResult] = []

    for use_case, prompt in PROMPTS.items():
        print(f"  [{use_case}]", flush=True)
        for i in range(runs):
            print(f"    run {i+1}/{runs}...", end=" ", flush=True)
            result = _run_call(use_case, prompt, model, dry_run)
            all_results.append(result)
            if result.success:
                print(f"OK  tokens={result.total_tokens}  cost=${result.cost_usd:.6f}  "
                      f"latency={result.latency_ms:.0f}ms")
            else:
                print(f"FAIL  {result.error}")
            if not dry_run and i < runs - 1:
                time.sleep(1)  # avoid rate limits

    summary, unit_economics = _compute_summary(all_results)

    report = BenchmarkReport(
        generated_at=datetime.now(timezone.utc).isoformat(),
        model=model,
        runs_per_use_case=runs,
        results=[asdict(r) for r in all_results],
        summary=summary,
        unit_economics=unit_economics,
    )
    return report


def _print_report(report: BenchmarkReport) -> None:
    print(f"\n{'='*65}")
    print(f"  LLM COST BENCHMARK RESULTS — {report.model}")
    print(f"{'='*65}")
    for uc, stats in report.summary.items():
        if "error" in stats:
            print(f"\n  {uc}: FAILED — {stats['error']}")
            continue
        print(f"\n  {uc}:")
        print(f"    Avg tokens   : {stats['avg_total_tokens']}")
        print(f"    Avg cost     : ${stats['avg_cost_usd']:.6f} USD")
        print(f"    Avg latency  : {stats['avg_latency_ms']:.0f} ms")
    ue = report.unit_economics
    print(f"\n  Unit Economics:")
    print(f"    Per narrative (full workflow) : ${ue['total_cost_per_narrative_workflow_usd']:.6f}")
    print(f"    Narratives per $1             : {ue['narratives_per_dollar']:.0f}")
    print(f"    Monthly LLM cost (500/day)    : ${ue['monthly_cost_at_500_narratives_usd']:.2f}")
    print(f"    Monthly LLM cost (2000/day)   : ${ue['monthly_cost_at_2000_narratives_usd']:.2f}")
    print(f"{'='*65}\n")


def main():
    from app.config.llm_config import MODEL as DEFAULT_MODEL

    parser = argparse.ArgumentParser(description="Benchmark LLM cost per narrative workflow")
    parser.add_argument("--model", default=os.getenv("LLM_MODEL", DEFAULT_MODEL))
    parser.add_argument("--runs", type=int, default=3, help="Calls per use case")
    parser.add_argument("--dry-run", action="store_true",
                        help="Estimate cost from token counts only, no real API calls")
    parser.add_argument("--output", default="logs/llm_cost_benchmark.json")
    args = parser.parse_args()

    report = run_benchmark(args.model, args.runs, args.dry_run)
    _print_report(report)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as f:
        json.dump(asdict(report), f, indent=2)
    print(f"Report saved: {out}\n")


if __name__ == "__main__":
    main()
