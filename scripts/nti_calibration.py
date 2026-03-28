"""NTI calibration CLI.

Supports two workflows:
1. Interactive analyst review of recent NTI-scored narratives.
2. Non-interactive CSV import/reporting for a filled labeling sheet.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


def _tier_label(tier: str) -> str:
    colors = {
        "CRITICAL": "\033[91m",
        "HIGH": "\033[93m",
        "MEDIUM": "\033[96m",
        "LOW": "\033[92m",
    }
    reset = "\033[0m"
    return f"{colors.get(tier, '')}{tier}{reset}"


def _load_narratives(limit: int):
    """Return recent narratives with their NTI scores."""
    from app.storage.db_provider import connect, return_connection
    from app.storage.sql_backend import execute

    conn = connect()
    try:
        rows = execute(
            conn,
            f"""
            SELECT gn.id, gn.narrative_title, gn.risk_level, gn.created_at,
                   ns.nti_score, ns.tier, ns.confidence
            FROM generated_narratives gn
            LEFT JOIN nti_scores ns ON ns.narrative_id = gn.id
            WHERE ns.nti_score IS NOT NULL
            ORDER BY ns.nti_score DESC
            LIMIT {limit}
            """,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        return_connection(conn)


def _override_tier_for(response: str, current_tier: str) -> str:
    """Map analyst keystroke to an override tier."""
    tiers = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    idx = tiers.index(current_tier) if current_tier in tiers else 1
    if response == "h":
        return tiers[max(0, idx - 1)]
    if response == "l":
        return tiers[min(len(tiers) - 1, idx + 1)]
    return current_tier


def _print_header() -> None:
    print("\n" + "=" * 64)
    print("  NTI Calibration Session")
    print("  Commands: (c)orrect  (h) too high  (l) too low  (s)kip  (q)uit")
    print("=" * 64)


def _print_csv_report(report: dict) -> None:
    print("\n" + "=" * 64)
    print("  NTI CSV Calibration Report")
    print("=" * 64)
    print(f"  Labels file:     {report['csv_path']}")
    print(f"  Analyst id:      {report['analyst_id']}")
    print(f"  Total labeled:   {report['total_labeled_rows']}")
    print(f"  Matched rows:    {report['matched_rows']}")
    print(f"  Imported rows:   {report['imported_rows']}")
    print(f"  Duplicate rows:  {report['duplicate_rows']}")
    print(f"  Unmatched rows:  {report['unmatched_rows']}")

    print("\n  Label distribution:")
    for label, count in sorted(report.get("label_distribution", {}).items()):
        print(f"    {label:<10} {count}")

    if report.get("narrative_type_distribution"):
        print("\n  Narrative types:")
        for label, count in sorted(report["narrative_type_distribution"].items()):
            print(f"    {label:<16} {count}")

    if report.get("sentiment_distribution"):
        print("\n  Sentiment:")
        for label, count in sorted(report["sentiment_distribution"].items()):
            print(f"    {label:<10} {count}")

    corr = report.get("spearman_correlation")
    corr_text = "n/a" if corr is None else f"{corr:.3f}"
    print(f"\n  Spearman correlation: {corr_text}")
    print(f"  Interpretation:       {report.get('correlation_interpretation', '')}")

    if report.get("unmatched_examples"):
        print("\n  Unmatched examples:")
        for row in report["unmatched_examples"][:5]:
            print(f"    {row.get('event_id')} -> {row.get('reason')}")


def run_csv(labels_path: str, analyst_id: str | None = None) -> None:
    from app.storage.database import init_db
    from app.services.nti_calibration import (
        default_csv_analyst_id,
        get_feedback_summary,
        import_csv_calibration_labels,
        suggest_weight_adjustments,
    )

    init_db()
    analyst = analyst_id or default_csv_analyst_id(labels_path)
    report = import_csv_calibration_labels(labels_path, analyst_id=analyst)
    _print_csv_report(report)

    summary = get_feedback_summary()
    print("\n" + "-" * 64)
    print(f"  Cumulative feedback: {summary['total']} total ratings")
    print(f"    Upgrade rate:   {summary.get('upgrade_rate', 0):.0%}")
    print(f"    Downgrade rate: {summary.get('downgrade_rate', 0):.0%}")
    print(f"    Agreed count:   {summary.get('agreed', 0)}")

    suggestion = suggest_weight_adjustments()
    print("\n" + "-" * 64)
    print("  Suggested weights:")
    if suggestion.get("suggested_weights") is None:
        need = suggestion.get("min_feedback_needed", 10)
        current = suggestion.get("current_feedback", 0)
        print(f"    Not enough feedback yet ({current}/{need} needed).")
        return

    print(f"    {suggestion['suggestion']}")
    for key, value in sorted(suggestion["suggested_weights"].items()):
        print(f"    {key:<26} {value:.4f}")
    print("\n  Report only: no weight set was saved or activated.")


def run(limit: int = 20, analyst_id: str = "analyst", auto_apply: bool = False):
    from app.storage.database import init_db

    init_db()
    narratives = _load_narratives(limit)
    if not narratives:
        print("[calibration] No narratives with NTI scores found. Run the pipeline first.")
        return

    from app.services.nti_calibration import (
        activate_weight_set,
        detect_score_drift,
        get_feedback_summary,
        record_analyst_feedback,
        save_weight_set,
        suggest_weight_adjustments,
    )

    _print_header()
    print(f"  Reviewing {len(narratives)} narratives (analyst: {analyst_id})\n")

    reviewed = correct = overridden = skipped = 0

    for i, row in enumerate(narratives, 1):
        narrative_id = row["id"]
        title = (row.get("narrative_title") or "Untitled")[:80]
        tier = row.get("tier") or row.get("risk_level") or "MEDIUM"
        nti = float(row.get("nti_score") or 0.0)
        confidence = float(row.get("confidence") or 0.0)
        created_at = row.get("created_at", "")[:19]

        print(f"\n[{i}/{len(narratives)}] {title}")
        print(f"  NTI score:  {nti:.1f}   Tier: {_tier_label(tier)}   Confidence: {confidence:.0%}")
        print(f"  Created:    {created_at}")

        while True:
            try:
                resp = input("  -> ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                resp = "q"

            if resp in ("c", "h", "l", "s", "q"):
                break
            print("     Enter c / h / l / s / q")

        reviewed += 1

        if resp == "q":
            print("\n  [calibration] Stopping early.")
            break
        if resp == "s":
            skipped += 1
            continue
        if resp == "c":
            correct += 1
            record_analyst_feedback(
                narrative_id=narrative_id,
                override_tier=tier,
                reason="analyst confirmed correct",
                analyst_id=analyst_id,
                original_nti=nti,
            )
        else:
            override = _override_tier_for(resp, tier)
            overridden += 1
            direction = "down too high" if resp == "h" else "up too low"
            print(f"     Override: {_tier_label(override)} ({direction})")
            record_analyst_feedback(
                narrative_id=narrative_id,
                override_tier=override,
                reason=f"analyst: score {direction}",
                analyst_id=analyst_id,
                original_nti=nti,
            )

    print("\n" + "-" * 64)
    print(
        f"  Session complete: {reviewed} reviewed | {correct} correct | "
        f"{overridden} overridden | {skipped} skipped"
    )

    summary = get_feedback_summary()
    print(f"\n  Cumulative feedback: {summary['total']} total ratings")
    print(
        f"    Upgrade rate:   {summary.get('upgrade_rate', 0):.0%}  "
        "(analysts think system misses threats)"
    )
    print(
        f"    Downgrade rate: {summary.get('downgrade_rate', 0):.0%}  "
        "(analysts think system over-flags)"
    )

    print("\n" + "-" * 64)
    print("  Checking weight adjustment suggestions...")
    suggestion = suggest_weight_adjustments()

    if suggestion.get("suggested_weights") is None:
        need = suggestion.get("min_feedback_needed", 10)
        current = suggestion.get("current_feedback", 0)
        print(f"  Not enough feedback yet ({current}/{need} needed). Keep rating narratives.")
        return

    print(f"\n  Suggestion: {suggestion['suggestion']}")
    print("\n  Suggested weights:")
    for key, value in sorted(suggestion["suggested_weights"].items()):
        print(f"    {key:<26} {value:.4f}")

    version = datetime.now(timezone.utc).strftime("calibrated_%Y%m%d_%H%M")
    saved = save_weight_set(
        name=version,
        weights=suggestion["suggested_weights"],
        notes=f"Analyst calibration session - {suggestion['suggestion']}",
        activate=False,
    )

    if not saved:
        print("  Failed to save weight set - check logs.")
        return

    print(f"\n  Weight set saved as '{version}' (not yet active)")
    print("  Running drift check against live narratives...")
    drift = detect_score_drift(version, limit=100)
    level = "SIGNIFICANT" if drift.get("significant") else "safe"
    print(f"\n  Drift rate: {drift.get('drift_rate', 0):.1%}  ({level})")
    print(f"  {drift.get('recommendation', '')}")

    if auto_apply:
        activate_weight_set(version)
        print(f"\n  Weight set '{version}' ACTIVATED (--auto-apply)")
        return

    apply = input("\n  Activate this weight set now? [y/N] ").strip().lower()
    if apply == "y":
        activate_weight_set(version)
        print(f"  Weight set '{version}' ACTIVATED")
    else:
        print("  Weight set saved but not activated. Activate later with:")
        print("    from app.services.nti_calibration import activate_weight_set")
        print(f"    activate_weight_set('{version}')")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NTI Calibration - analyst narrative review")
    parser.add_argument(
        "--labels",
        type=str,
        default=None,
        help="Path to a labeled CSV for non-interactive calibration",
    )
    parser.add_argument("--limit", type=int, default=20, help="Number of narratives to review")
    parser.add_argument("--analyst", type=str, default=None, help="Analyst identifier")
    parser.add_argument("--auto-apply", action="store_true", help="Auto-activate suggested weights")
    args = parser.parse_args()

    if args.labels:
        if args.auto_apply:
            parser.error("--auto-apply is not supported with --labels")
        labels_path = Path(args.labels)
        if not labels_path.exists():
            parser.error(f"labels file not found: {labels_path}")
        run_csv(str(labels_path), analyst_id=args.analyst)
    else:
        run(limit=args.limit, analyst_id=args.analyst or "analyst", auto_apply=args.auto_apply)
