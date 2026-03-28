"""CIB Calibration CLI — analyst reviews CIB-flagged events and marks ground truth.

Walk through recent CIB-flagged events one by one and mark each as:
  - Correctly flagged coordinated inauthentic behaviour
  - False positive (organic content, threshold too sensitive)
  - Missed case (should have been flagged but wasn't)

After the session, the script suggests threshold adjustments and persists
the ground truth labels for future calibration runs.

Usage:
    python scripts/cib_calibration.py              # review 20 flagged events
    python scripts/cib_calibration.py --limit 40   # review more
    python scripts/cib_calibration.py --also-unflagged  # include low-score events

Keyboard shortcuts:
    y   yes — correctly flagged as CIB
    n   no  — false positive (organic, not coordinated)
    m   miss — score too low; this IS coordinated and should have scored higher
    s   skip
    q   quit
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# ── Current threshold defaults (mirroring cib_detector.py) ──────────────────
_DEFAULT_THRESHOLDS = {
    "COSINE_SIMILAR":           0.92,
    "COSINE_CLONE":             0.97,
    "SYNC_WINDOW_MINUTES":      15,
    "MIN_PLATFORMS_FOR_FLAG":   2,
    "SUSPICIOUS_MIN_SCORE":     0.30,
    "LIKELY_CIB_MIN_SCORE":     0.60,
    "HIGH_CIB_MIN_SCORE":       0.90,
}

_TIER_COLORS = {
    "HIGH":     "\033[91m",
    "MEDIUM":   "\033[93m",
    "LOW":      "\033[92m",
}
_RESET = "\033[0m"


def _color_score(score: float) -> str:
    if score >= 0.60:
        return f"{_TIER_COLORS['HIGH']}{score:.3f}{_RESET}"
    if score >= 0.30:
        return f"{_TIER_COLORS['MEDIUM']}{score:.3f}{_RESET}"
    return f"{_TIER_COLORS['LOW']}{score:.3f}{_RESET}"


def _load_flagged_events(limit: int, also_unflagged: bool = False):
    from app.storage.db_provider import connect, return_connection
    from app.storage.sql_backend import execute
    conn = connect()
    try:
        if also_unflagged:
            rows = execute(
                conn,
                f"""
                SELECT event_id, platform, source, title, content, created_at,
                       cib_score, cib_flag
                FROM narrative_events
                WHERE cib_score IS NOT NULL
                ORDER BY cib_score DESC
                LIMIT {limit}
                """,
            ).fetchall()
        else:
            rows = execute(
                conn,
                f"""
                SELECT event_id, platform, source, title, content, created_at,
                       cib_score, cib_flag
                FROM narrative_events
                WHERE cib_flag = 1
                ORDER BY cib_score DESC
                LIMIT {limit}
                """,
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        return_connection(conn)


def _persist_label(event_id: str, label: str, analyst_id: str, score: float):
    """Store analyst ground truth label in DB (audit table if available)."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres
        ph = "%s" if is_postgres() else "?"
        conn = connect()
        try:
            execute(
                conn,
                f"""
                CREATE TABLE IF NOT EXISTS cib_analyst_labels (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id    TEXT NOT NULL,
                    analyst_id  TEXT NOT NULL,
                    label       TEXT NOT NULL,
                    cib_score   REAL,
                    created_at  TEXT NOT NULL
                )
                """,
            )
            execute(
                conn,
                f"""
                INSERT INTO cib_analyst_labels
                    (event_id, analyst_id, label, cib_score, created_at)
                VALUES ({ph},{ph},{ph},{ph},{ph})
                """,
                (event_id, analyst_id, label, score, datetime.now(timezone.utc).isoformat()),
            )
            conn.commit()
        finally:
            return_connection(conn)
    except Exception as exc:
        pass  # non-fatal — calibration runs without persistence too


def _load_labels():
    """Load all stored analyst labels for calibration analysis."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute
        conn = connect()
        try:
            rows = execute(
                conn,
                "SELECT label, cib_score FROM cib_analyst_labels",
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            return_connection(conn)
    except Exception:
        return []


def _suggest_thresholds(labels) -> dict:
    """Analyze ground-truth labels and suggest threshold adjustments.

    Logic:
    - Many false positives at low scores → raise SUSPICIOUS_MIN_SCORE
    - Many misses (low-scored events that are actually CIB) → lower thresholds
    - False positives at high scores → raise LIKELY_CIB threshold
    """
    if not labels:
        return {}

    total       = len(labels)
    fp          = [l for l in labels if l["label"] == "FALSE_POSITIVE"]
    tp          = [l for l in labels if l["label"] == "TRUE_POSITIVE"]
    missed      = [l for l in labels if l["label"] == "MISSED"]

    fp_rate     = len(fp) / total
    miss_rate   = len(missed) / total

    suggestions = dict(_DEFAULT_THRESHOLDS)
    notes = []

    # False positive analysis
    if fp:
        fp_scores = [l["cib_score"] for l in fp if l["cib_score"] is not None]
        if fp_scores:
            fp_max = max(fp_scores)
            fp_avg = sum(fp_scores) / len(fp_scores)
            if fp_avg > 0.40:
                # FPs clustering around medium scores — raise suspicious threshold
                new_threshold = min(0.55, round(fp_avg + 0.05, 2))
                suggestions["SUSPICIOUS_MIN_SCORE"] = new_threshold
                notes.append(
                    f"FP avg score {fp_avg:.2f} → raise SUSPICIOUS threshold to {new_threshold}"
                )

    # Missed case analysis
    if missed:
        miss_scores = [l["cib_score"] for l in missed if l["cib_score"] is not None]
        if miss_scores:
            miss_max = max(miss_scores)
            if miss_max < 0.30:
                # Misses are below flag threshold — consider lower SYNC_WINDOW
                suggestions["SYNC_WINDOW_MINUTES"] = max(10, _DEFAULT_THRESHOLDS["SYNC_WINDOW_MINUTES"] - 5)
                notes.append(
                    f"Missed CIBs at low scores → tighten SYNC_WINDOW to {suggestions['SYNC_WINDOW_MINUTES']}min"
                )

    # Overall precision
    if fp_rate > 0.30:
        notes.append(
            f"High false-positive rate ({fp_rate:.0%}) — consider tightening similarity thresholds"
        )
    if miss_rate > 0.20:
        notes.append(
            f"Miss rate {miss_rate:.0%} — consider relaxing thresholds or broadening platform window"
        )

    return {"suggestions": suggestions, "notes": notes, "stats": {
        "total": total, "true_positives": len(tp),
        "false_positives": len(fp), "missed": len(missed),
        "precision": round(len(tp) / (len(tp) + len(fp)), 3) if (tp or fp) else None,
    }}


def run(limit: int = 20, analyst_id: str = "analyst", also_unflagged: bool = False):
    from app.storage.database import init_db
    init_db()

    events = _load_flagged_events(limit, also_unflagged=also_unflagged)
    if not events:
        print("[cib_calibration] No CIB-flagged events found. Run the pipeline first.")
        return

    print("\n" + "=" * 64)
    print("  CIB Calibration Session")
    print("  Commands: (y) correct  (n) false-pos  (m) missed  (s)kip  (q)uit")
    print("=" * 64)
    print(f"  Reviewing {len(events)} events (analyst: {analyst_id})\n")

    true_positives = false_positives = missed = skipped = 0

    for i, row in enumerate(events, 1):
        event_id = row["event_id"]
        platform = row.get("platform", "?")
        source   = (row.get("source") or "?")[:30]
        title    = (row.get("title") or row.get("content") or "")[:80]
        score    = float(row.get("cib_score") or 0.0)
        flag     = bool(row.get("cib_flag"))

        print(f"\n[{i}/{len(events)}] {title}")
        print(f"  Platform: {platform:<12}  Source: {source}")
        print(f"  CIB score: {_color_score(score)}   Flagged: {'YES' if flag else 'NO'}")

        while True:
            try:
                resp = input("  → ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                resp = "q"
            if resp in ("y", "n", "m", "s", "q"):
                break
            print("     Enter y / n / m / s / q")

        if resp == "q":
            print("\n  [cib_calibration] Stopping early.")
            break
        if resp == "s":
            skipped += 1
            continue

        label = {"y": "TRUE_POSITIVE", "n": "FALSE_POSITIVE", "m": "MISSED"}[resp]
        _persist_label(event_id, label, analyst_id, score)

        if resp == "y":
            true_positives += 1
        elif resp == "n":
            false_positives += 1
        else:
            missed += 1
            print("     Marked as MISSED — score was too low for actual CIB")

    # ── Summary ────────────────────────────────────────────────────────────────
    reviewed = true_positives + false_positives + missed
    print("\n" + "─" * 64)
    print(f"  Session: {reviewed} reviewed | {true_positives} TP | "
          f"{false_positives} FP | {missed} missed | {skipped} skipped")

    if reviewed > 0 and (false_positives + missed) > 0:
        precision = true_positives / (true_positives + false_positives) if (true_positives + false_positives) else 0
        print(f"  Session precision: {precision:.0%}  "
              f"({false_positives} false positives this run)")

    # ── Threshold suggestions from all historical labels ───────────────────────
    all_labels = _load_labels()
    print(f"\n  Total ground-truth labels in DB: {len(all_labels)}")

    if len(all_labels) < 10:
        print(f"  Need ≥10 labels for threshold suggestions (have {len(all_labels)}).")
        print("  Keep running calibration sessions to accumulate ground truth.")
        return

    analysis = _suggest_thresholds(all_labels)
    stats    = analysis.get("stats", {})
    notes    = analysis.get("notes", [])
    suggest  = analysis.get("suggestions", {})

    print(f"\n  Cumulative precision: {stats.get('precision', 'N/A')}")
    if notes:
        print("\n  Recommendations:")
        for note in notes:
            print(f"    • {note}")

    if suggest != _DEFAULT_THRESHOLDS:
        print("\n  Suggested threshold changes:")
        for k, v in suggest.items():
            default = _DEFAULT_THRESHOLDS.get(k)
            if v != default:
                print(f"    {k:<35} {default} → {v}")
        print("\n  To apply these, update the constants at the top of app/intelligence/cib_detector.py")

        # Persist suggestions as a JSON file for reference
        out = f"logs/cib_calibration_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}.json"
        try:
            os.makedirs("logs", exist_ok=True)
            with open(out, "w", encoding="utf-8") as f:
                json.dump({
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "analyst":      analyst_id,
                    "stats":        stats,
                    "notes":        notes,
                    "suggested_thresholds": suggest,
                }, f, indent=2)
            print(f"  Report saved: {out}")
        except Exception:
            pass
    else:
        print("\n  ✓ Current thresholds look well-calibrated — no changes suggested.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CIB Calibration — analyst ground-truth labelling")
    parser.add_argument("--limit",          type=int,  default=20,       help="Events to review")
    parser.add_argument("--analyst",        type=str,  default="analyst", help="Analyst identifier")
    parser.add_argument("--also-unflagged", action="store_true",          help="Include low-score events to catch misses")
    args = parser.parse_args()

    run(limit=args.limit, analyst_id=args.analyst, also_unflagged=args.also_unflagged)
