"""Export a stratified 200-row labeling set for NTI calibration.

Draws from NTI-SCORED narratives in narratives.db (SQLite).  Each row is one
scored narrative (the unit NTI actually measures), with one representative
event's content attached.  This keeps the labeling unit and scoring unit
aligned so nti_calibration.py can match every row directly by narrative_id.

Previous version exported from raw narrative_events — that set cannot be
calibrated because event_ids have no direct path to nti_scores.

Output: labeling_set_YYYYMMDD.csv — ready for analyst labeling.

Usage:
    python scripts/export_nti_labeling_set.py
    python scripts/export_nti_labeling_set.py --db path/to/narratives.db --out my_labels.csv
    python scripts/export_nti_labeling_set.py --min-length 80 --total 300
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

# ── Strata definition ─────────────────────────────────────────────────────────
# Stratified by the representative event's source, same groups as before.
# Targets sum to 200.  Shortfall from small strata is redistributed to others.

STRATA = [
    ("reddit",    ["reddit_search", "reddit", "reddit:india", "reddit:indiaspeaks",
                   "reddit:technology", "reddit:politics", "reddit:geopolitics",
                   "reddit:worldnews", "reddit:economics"],               60),
    ("mastodon",  ["mastodon"],                                            40),
    ("youtube",   ["youtube"],                                             30),
    ("news_rss",  ["NYT > World News", "BBC News",
                   "Al Jazeera \ufffd Breaking News, World News and Video from Al Jazeera",
                   "Bloomberg Politics", "Times of India", "Business Line",
                   "mint - news", "Sportskeeda"],                          50),
    ("other",     None,                                                    20),  # everything remaining
]

TOTAL_TARGET   = 200
MIN_LENGTH     = 80
EXCLUDE_SOURCE = "google_news"

# ── Label columns (blank — for analyst to fill) ───────────────────────────────
LABEL_COLS = [
    "label_risk_score",      # low / medium / high / critical
    "label_narrative_type",  # disinformation / misinformation / propaganda / discussion / neutral / satire
    "label_sentiment",       # positive / neutral / negative
    "label_notes",           # free text — anomalies, uncertainty, corrections
]


def _placeholders(lst: list) -> str:
    return ",".join("?" * len(lst))


def _fetch_stratum(
    conn: sqlite3.Connection,
    sources: list | None,
    exclude_narrative_ids: set,
    min_len: int,
    limit: int,
) -> list[dict]:
    """Fetch scored narratives for one stratum.

    Joins narratives -> nti_scores -> representative narrative_event.
    The representative event is the one with the longest content for its
    narrative (most signal-rich for labeling); ties broken by created_at DESC.
    """
    exclude_clause = ""
    exclude_params: list = []
    if exclude_narrative_ids:
        exclude_clause = (
            f"AND n.id NOT IN ({_placeholders(list(exclude_narrative_ids))})"
        )
        exclude_params = list(exclude_narrative_ids)

    if sources is not None:
        source_clause = f"AND e.source IN ({_placeholders(sources)})"
        source_params = sources
    else:
        source_clause = ""
        source_params = []

    # Subquery picks one representative event per narrative:
    # longest content that meets the min_length threshold, not google_news.
    sql = f"""
        SELECT
            n.id            AS narrative_id,
            n.source        AS narrative_source,
            n.narrative_type,
            n.risk_score    AS narrative_risk_score,
            n.sentiment     AS narrative_sentiment,
            n.created_at    AS narrative_created_at,
            s.nti_score,
            s.tier,
            s.drivers,
            s.confidence,
            s.weight_set_name,
            e.event_id,
            e.source        AS event_source,
            e.platform,
            e.url,
            e.created_at    AS event_created_at,
            e.content
        FROM narratives n
        JOIN nti_scores s
            ON CAST(s.narrative_id AS INTEGER) = n.id
        JOIN narrative_events e
            ON e.legacy_narrative_id = n.id
        WHERE LENGTH(e.content) >= ?
          AND e.source NOT LIKE ?
          {source_clause}
          {exclude_clause}
          -- one representative event per narrative: longest content
          AND e.event_id = (
              SELECT event_id FROM narrative_events
              WHERE legacy_narrative_id = n.id
                AND LENGTH(content) >= ?
                AND source NOT LIKE ?
              ORDER BY LENGTH(content) DESC, created_at DESC
              LIMIT 1
          )
        ORDER BY RANDOM()
        LIMIT ?
    """
    params = [
        min_len, f"%{EXCLUDE_SOURCE}%",
        *source_params,
        *exclude_params,
        min_len, f"%{EXCLUDE_SOURCE}%",
        limit * 3,
    ]
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def _sample(pool: list[dict], n: int) -> list[dict]:
    return random.sample(pool, min(n, len(pool)))


def _parse_drivers(raw: str | None) -> dict:
    """Return signal breakdown dict from JSON drivers list."""
    if not raw:
        return {}
    try:
        drivers = json.loads(raw)
        return {d["signal"]: d.get("weighted_score", d.get("score", "")) for d in drivers}
    except Exception:
        return {}


def export(db_path: Path, out_path: Path, min_length: int, total: int, seed: int) -> None:
    random.seed(seed)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    # Verify nti_scores has data
    scored_count = conn.execute("SELECT COUNT(DISTINCT narrative_id) FROM nti_scores").fetchone()[0]
    if scored_count == 0:
        print("ERROR: nti_scores table is empty — run the NTI scoring pipeline first")
        sys.exit(1)
    print(f"Scored narratives available: {scored_count}")

    # Recalculate targets proportionally if total != 200
    scale = total / TOTAL_TARGET
    strata = [(name, srcs, max(1, round(tgt * scale))) for name, srcs, tgt in STRATA]

    selected: list[dict] = []
    selected_narrative_ids: set[int] = set()
    shortfall = 0

    for stratum, sources, target in strata:
        adjusted_target = target + shortfall
        pool = _fetch_stratum(conn, sources, selected_narrative_ids, min_length, adjusted_target)
        sample = _sample(pool, adjusted_target)
        shortfall = max(0, adjusted_target - len(sample))

        for row in sample:
            row["stratum"] = stratum
            selected_narrative_ids.add(row["narrative_id"])
            selected.append(row)

        print(f"  {stratum:12s}  target={adjusted_target:3d}  got={len(sample):3d}"
              + (f"  WARNING shortfall={shortfall}" if shortfall else ""))

    conn.close()

    if not selected:
        print("ERROR: no rows selected — check db path, min_length, and that NTI scoring has run")
        sys.exit(1)

    # Shuffle so strata are interleaved
    random.shuffle(selected)

    # ── Write CSV ──────────────────────────────────────────────────────────────
    fieldnames = [
        "row_num",
        "narrative_id",          # PRIMARY KEY — calibration joins on this
        "event_id",              # representative event (informational)
        "stratum",
        "event_source",
        "platform",
        "event_created_at",
        "url",
        "content_preview",       # first 300 chars for spreadsheet readability
        "content",               # full representative event content
        # NTI model output — what the scorer said
        "nti_score",
        "nti_tier",
        "nti_confidence",
        "nti_weight_set",
        # Classifier fields from narrative record (may be empty for older rows)
        "existing_narrative_type",
        "existing_risk_score",
        "existing_sentiment",
        # Analyst label columns (blank)
        *LABEL_COLS,
    ]

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for i, row in enumerate(selected, start=1):
            writer.writerow({
                "row_num":                i,
                "narrative_id":           row["narrative_id"],
                "event_id":               row.get("event_id", ""),
                "stratum":                row.get("stratum", ""),
                "event_source":           row.get("event_source", ""),
                "platform":               row.get("platform", ""),
                "event_created_at":       row.get("event_created_at", ""),
                "url":                    row.get("url", ""),
                "content_preview":        (row.get("content") or "")[:300].replace("\n", " "),
                "content":                row.get("content", ""),
                "nti_score":              row.get("nti_score", ""),
                "nti_tier":               row.get("tier", ""),
                "nti_confidence":         row.get("confidence", ""),
                "nti_weight_set":         row.get("weight_set_name", ""),
                "existing_narrative_type": row.get("narrative_type", ""),
                "existing_risk_score":    row.get("narrative_risk_score", ""),
                "existing_sentiment":     row.get("narrative_sentiment", ""),
                "label_risk_score":       "",
                "label_narrative_type":   "",
                "label_sentiment":        "",
                "label_notes":            "",
            })

    print(f"\nExported {len(selected)} rows -> {out_path}")
    print(f"Primary key: narrative_id  (calibration-ready)")
    print(f"Columns: {', '.join(LABEL_COLS)}")
    print("\nLabel guide:")
    print("  label_risk_score      low | medium | high | critical")
    print("  label_narrative_type  disinformation | misinformation | propaganda | discussion | neutral | satire")
    print("  label_sentiment       positive | neutral | negative")
    print("  label_notes           free text — flag anomalies or uncertainty")


def main() -> None:
    parser = argparse.ArgumentParser(description="Export NTI labeling set (narrative-layer)")
    parser.add_argument("--db",         default="narratives.db",  help="Path to SQLite DB")
    parser.add_argument("--out",        default=None,             help="Output CSV path (default: labeling_set_YYYYMMDD.csv)")
    parser.add_argument("--min-length", type=int, default=MIN_LENGTH, help="Minimum content length (default: 80)")
    parser.add_argument("--total",      type=int, default=TOTAL_TARGET, help="Total rows to export (default: 200)")
    parser.add_argument("--seed",       type=int, default=42,     help="Random seed for reproducibility (default: 42)")
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        print(f"ERROR: database not found: {db_path}")
        sys.exit(1)

    out_path = (Path(args.out) if args.out
                else Path(f"labeling_set_{datetime.now().strftime('%Y%m%d')}.csv"))

    print(f"Source DB : {db_path}")
    print(f"Output    : {out_path}")
    print(f"Min length: {args.min_length} chars")
    print(f"Total rows: {args.total}")
    print(f"Seed      : {args.seed}\n")
    print("Strata:")

    export(db_path, out_path, args.min_length, args.total, args.seed)


if __name__ == "__main__":
    main()
