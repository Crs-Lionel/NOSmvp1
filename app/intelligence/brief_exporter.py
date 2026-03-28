"""
PDF Analyst Brief Exporter for Narrative OS.

Generates professional PDF intelligence reports from analyst brief data.
Produces a clean, printable report suitable for government and enterprise clients.

Dependencies (add to requirements.txt):
    weasyprint>=60.0    # HTML → PDF renderer

If weasyprint is not installed, export_brief_html() can be used as a fallback
to write the HTML version for printing-to-PDF in browser.

Usage:
    from app.intelligence.brief_exporter import export_brief_pdf, export_brief_html

    # Generate PDF (requires weasyprint)
    pdf_bytes = export_brief_pdf(narrative_id=42)

    # Write to disk
    Path("report.pdf").write_bytes(pdf_bytes)
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.services.logger import get_logger

logger = get_logger("brief_exporter")
IST = ZoneInfo("Asia/Kolkata")

# ── Report CSS (Palantir-inspired: dark header, clean data tables) ─────────────

_CSS = """
@page {
    size: A4;
    margin: 20mm 18mm 20mm 18mm;
    @top-center {
        content: "NARRATIVE OS — INTELLIGENCE BRIEF";
        font-family: 'Helvetica Neue', sans-serif;
        font-size: 8pt;
        color: #666;
        letter-spacing: 2px;
    }
    @bottom-right {
        content: "Page " counter(page) " of " counter(pages);
        font-family: 'Helvetica Neue', sans-serif;
        font-size: 8pt;
        color: #666;
    }
}

body {
    font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
    font-size: 10pt;
    color: #1a1a2e;
    background: #ffffff;
    line-height: 1.5;
    margin: 0;
    padding: 0;
}

/* Cover / header */
.cover {
    background: #1a1a2e;
    color: white;
    padding: 24pt 20pt;
    margin: -20pt -18pt 20pt -18pt;
}
.cover-label {
    font-size: 7pt;
    letter-spacing: 3px;
    color: #8892b0;
    text-transform: uppercase;
    margin-bottom: 6pt;
}
.cover-title {
    font-size: 18pt;
    font-weight: bold;
    margin: 0 0 8pt 0;
    line-height: 1.2;
}
.cover-meta {
    font-size: 8pt;
    color: #8892b0;
    margin-top: 8pt;
}
.cover-tier {
    display: inline-block;
    padding: 3pt 10pt;
    border-radius: 3pt;
    font-size: 9pt;
    font-weight: bold;
    letter-spacing: 1px;
    margin-top: 10pt;
}
.tier-CRITICAL { background: #dc2626; color: white; }
.tier-HIGH     { background: #f97316; color: white; }
.tier-MEDIUM   { background: #eab308; color: #1a1a2e; }
.tier-LOW      { background: #22c55e; color: white; }

/* Sections */
h2 {
    font-size: 11pt;
    font-weight: bold;
    color: #1a1a2e;
    border-bottom: 1.5pt solid #1a1a2e;
    padding-bottom: 3pt;
    margin-top: 18pt;
    margin-bottom: 8pt;
    text-transform: uppercase;
    letter-spacing: 1px;
}

h3 {
    font-size: 9.5pt;
    font-weight: bold;
    color: #334155;
    margin-top: 12pt;
    margin-bottom: 4pt;
}

p {
    margin: 0 0 6pt 0;
}

/* Data tables */
table {
    width: 100%;
    border-collapse: collapse;
    margin: 8pt 0;
    font-size: 9pt;
}
th {
    background: #1a1a2e;
    color: white;
    padding: 5pt 8pt;
    text-align: left;
    font-size: 8pt;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}
td {
    padding: 5pt 8pt;
    border-bottom: 0.5pt solid #e2e8f0;
    vertical-align: top;
}
tr:nth-child(even) td {
    background: #f8fafc;
}

/* NTI score bar */
.nti-bar-outer {
    background: #e2e8f0;
    border-radius: 3pt;
    height: 10pt;
    width: 100%;
    margin: 4pt 0;
}
.nti-bar-inner {
    height: 10pt;
    border-radius: 3pt;
}
.nti-score-label {
    font-size: 24pt;
    font-weight: bold;
    color: #1a1a2e;
}

/* Signal grid */
.signal-grid {
    display: table;
    width: 100%;
    margin: 8pt 0;
}
.signal-row {
    display: table-row;
}
.signal-label {
    display: table-cell;
    font-size: 8.5pt;
    color: #475569;
    padding: 3pt 8pt 3pt 0;
    width: 40%;
}
.signal-bar-cell {
    display: table-cell;
    vertical-align: middle;
    padding: 3pt 0;
}
.signal-bar-outer {
    background: #e2e8f0;
    border-radius: 2pt;
    height: 7pt;
    width: 100%;
}
.signal-bar-inner {
    height: 7pt;
    border-radius: 2pt;
    background: #3b82f6;
}
.signal-value {
    display: table-cell;
    font-size: 8pt;
    font-weight: bold;
    padding: 3pt 0 3pt 6pt;
    width: 30pt;
    text-align: right;
}

/* Callout boxes */
.callout {
    padding: 8pt 12pt;
    border-left: 3pt solid #3b82f6;
    background: #f0f9ff;
    margin: 8pt 0;
    font-size: 9.5pt;
}
.callout-critical { border-color: #dc2626; background: #fef2f2; }
.callout-high { border-color: #f97316; background: #fff7ed; }
.callout-warn { border-color: #eab308; background: #fefce8; }

.provenance-list {
    margin: 6pt 0 0 16pt;
    padding: 0;
}
.provenance-list li {
    margin-bottom: 4pt;
}

/* Recommended actions */
.action-list {
    list-style: none;
    padding: 0;
    margin: 0;
}
.action-list li {
    padding: 4pt 0 4pt 16pt;
    border-bottom: 0.5pt solid #e2e8f0;
    font-size: 9.5pt;
    position: relative;
}
.action-list li::before {
    content: "→";
    position: absolute;
    left: 0;
    color: #3b82f6;
    font-weight: bold;
}

/* Footer */
.report-footer {
    margin-top: 24pt;
    padding-top: 8pt;
    border-top: 0.5pt solid #cbd5e1;
    font-size: 7.5pt;
    color: #94a3b8;
}
"""


def _tier_color(tier: str) -> str:
    return {"CRITICAL": "#dc2626", "HIGH": "#f97316", "MEDIUM": "#eab308", "LOW": "#22c55e"}.get(tier, "#64748b")


def _score_bar(score: float, color: str) -> str:
    pct = min(100, max(0, score))
    return (
        f'<div class="nti-bar-outer"><div class="nti-bar-inner" '
        f'style="width:{pct:.0f}%;background:{color}"></div></div>'
    )


def _signal_bar(value: float, max_val: float = 1.0) -> str:
    pct = min(100, max(0, (value / max(max_val, 0.001)) * 100))
    return (
        f'<div class="signal-bar-outer"><div class="signal-bar-inner" '
        f'style="width:{pct:.0f}%"></div></div>'
    )


def _build_html(brief: dict[str, Any], narrative: dict[str, Any], lineage_report: dict[str, Any] | None = None) -> str:
    """Build the full HTML brief from dict data."""
    tier = str(narrative.get("risk_level") or brief.get("threat_assessment") or "UNKNOWN").upper()
    nti_score = float(narrative.get("nti_score") or narrative.get("risk_score") or 0)
    tier_color = _tier_color(tier)
    now = datetime.now(timezone.utc).astimezone(IST).strftime("%d %B %Y | %H:%M IST")

    parsed_label = {}
    raw_label = narrative.get("label")
    if isinstance(raw_label, dict):
        parsed_label = raw_label
    elif raw_label:
        try:
            cleaned = str(raw_label).replace("```json", "").replace("```", "").strip()
            parsed_label = json.loads(cleaned)
        except Exception:
            try:
                cleaned = str(raw_label).replace("```json", "").replace("```", "").strip()
                start = cleaned.find("{")
                end = cleaned.rfind("}")
                if start != -1 and end != -1 and end > start:
                    parsed_label = json.loads(cleaned[start : end + 1])
            except Exception:
                parsed_label = {}

    label = html.escape(
        str(
            brief.get("headline", {}).get("title")
            or parsed_label.get("narrative_title")
            or narrative.get("narrative_title")
            or f"Narrative #{narrative.get('id') or brief.get('narrative_id') or '?'}"
        )
    )
    exec_summary = html.escape(str(brief.get("executive_summary") or "No summary available."))
    spread_pattern = html.escape(str(brief.get("spread_pattern") or "Not determined."))
    recommended_action = html.escape(str(brief.get("recommended_action") or "Monitor and reassess."))
    counter_angle = html.escape(str(brief.get("counter_narrative_angle") or "To be determined."))
    narrative_id = narrative.get("id") or brief.get("narrative_id") or "?"
    source_info = brief.get("sources") or {}

    # Actors table
    actors = brief.get("key_actors") or narrative.get("actors_json") or []
    if isinstance(actors, str):
        import json
        try:
            actors = json.loads(actors)
        except Exception:
            actors = [a.strip() for a in actors.split(",") if a.strip()]
    actor_rows = "".join(
        f"<tr><td>{i+1}</td><td>{html.escape(str(a))}</td><td>—</td></tr>"
        for i, a in enumerate(actors[:10])
    ) or "<tr><td colspan='3'>No actors identified</td></tr>"

    # Signal breakdown
    signals = brief.get("signal_breakdown") or {}
    cib_score = float(signals.get("cib", narrative.get("cib_score", 0)) or 0)
    velocity = float(signals.get("velocity", narrative.get("velocity", 0)) or 0)
    source_reliability = float(signals.get("source_unreliability", 0) or 0)
    actor_risk = float(signals.get("actor_risk", 0) or 0)
    platform_spread = float(signals.get("platform_spread", 0) or 0)

    signal_rows = [
        ("CIB Score (weight: 30%)", cib_score, 1.0),
        ("Velocity (weight: 25%)", velocity, 1.0),
        ("Source Unreliability (weight: 20%)", source_reliability, 1.0),
        ("Actor Risk (weight: 15%)", actor_risk, 1.0),
        ("Platform Spread (weight: 10%)", platform_spread, 1.0),
    ]

    signal_html = '<div class="signal-grid">'
    for label_s, val, max_v in signal_rows:
        signal_html += (
            f'<div class="signal-row">'
            f'<div class="signal-label">{html.escape(label_s)}</div>'
            f'<div class="signal-bar-cell">{_signal_bar(val, max_v)}</div>'
            f'<div class="signal-value">{val:.2f}</div>'
            f'</div>'
        )
    signal_html += "</div>"

    # Recommended actions as list
    actions_raw = recommended_action
    action_items = [a.strip() for a in actions_raw.split(";") if a.strip()]
    if not action_items:
        action_items = [actions_raw]
    action_html = "<ul class='action-list'>" + "".join(f"<li>{a}</li>" for a in action_items) + "</ul>"

    post_count = int(narrative.get("post_count") or 0)
    platforms = str(narrative.get("platforms") or narrative.get("source") or "Multiple")
    source_platforms = source_info.get("platforms") or []
    source_post_count = source_info.get("post_count") or len(narrative.get("posts_json") or [])
    posts_sample = brief.get("posts_sample") or narrative.get("posts_json") or []
    evidence_rows = "".join(
        f"<li>{html.escape(str(post))}</li>"
        for post in posts_sample[:5]
    ) or "<li>No post-level evidence sample available.</li>"
    platform_label = ", ".join(str(platform) for platform in source_platforms) if source_platforms else "Not classified"
    lineage_report = lineage_report or {}
    lineage_chain = lineage_report.get("chain") or []
    lineage_operations = ", ".join(
        sorted({str(edge.get("operation")) for edge in lineage_chain if edge.get("operation")})
    ) or "Not captured"
    lineage_sources = ", ".join(
        sorted({str(edge.get("source_type")) for edge in lineage_chain if edge.get("source_type")})
    ) or "Not captured"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Narrative OS — Intelligence Brief #{narrative_id}</title>
<style>{_CSS}</style>
</head>
<body>

<div class="cover">
  <div class="cover-label">Narrative OS — Intelligence Brief</div>
  <div class="cover-title">{label}</div>
  <div class="cover-meta">Report ID: NOS-{narrative_id:04d} &nbsp;|&nbsp; Generated: {now}</div>
  <div><span class="cover-tier tier-{tier}">{tier} THREAT</span></div>
</div>

<h2>Executive Summary</h2>
<p>{exec_summary}</p>

<div class="callout{'  callout-critical' if tier == 'CRITICAL' else ' callout-high' if tier == 'HIGH' else ''}">
  <strong>Threat Assessment:</strong> {tier} &nbsp;|&nbsp;
  <strong>NTI Score:</strong> {nti_score:.1f}/100 &nbsp;|&nbsp;
  <strong>Posts Detected:</strong> {post_count:,} &nbsp;|&nbsp;
  <strong>Primary Platform:</strong> {html.escape(str(platforms))}
</div>

<h2>NTI Score Breakdown</h2>
<div class="nti-score-label" style="color:{tier_color}">{nti_score:.1f}</div>
{_score_bar(nti_score, tier_color)}
{signal_html}

<h2>Key Actors</h2>
<table>
  <tr><th>#</th><th>Actor</th><th>Risk Tier</th></tr>
  {actor_rows}
</table>

<h2>Spread Pattern</h2>
<p>{spread_pattern}</p>

<h2>Source Provenance</h2>
<p>
  This brief is grounded in the currently ingested narrative evidence set.
  Exported conclusions should be read together with the platform footprint and evidence sample below.
</p>
<table>
  <tr><th>Metric</th><th>Value</th></tr>
  <tr><td>Narrative ID</td><td>{narrative_id}</td></tr>
  <tr><td>Observed Posts</td><td>{int(source_post_count):,}</td></tr>
  <tr><td>Platform Footprint</td><td>{html.escape(platform_label)}</td></tr>
  <tr><td>Lineage Edges</td><td>{int(lineage_report.get('edge_count', 0)):,}</td></tr>
  <tr><td>Lineage Operations</td><td>{html.escape(lineage_operations)}</td></tr>
  <tr><td>Lineage Sources</td><td>{html.escape(lineage_sources)}</td></tr>
</table>

<h3>Evidence Sample</h3>
<ul class="provenance-list">
  {evidence_rows}
</ul>

<h2>Recommended Actions</h2>
{action_html}

<h2>Counter-Narrative Angle</h2>
<div class="callout">
  {counter_angle}
</div>

<div class="report-footer">
  Narrative OS &mdash; Confidential Intelligence Report &mdash; {now}<br>
  This report contains AI-assisted analysis. All factual claims must be verified by a qualified analyst before public use.
</div>

</body>
</html>"""


def export_brief_html(narrative_id: int, output_path: str | Path | None = None) -> str:
    """Generate the HTML brief for the given narrative. Returns the HTML string.

    Args:
        narrative_id: The ID of the narrative to generate a brief for.
        output_path: If provided, also writes the HTML to this path.
    """
    from app.intelligence.analyst_brief import generate_brief
    from app.storage.lineage_repository import export_lineage_report
    from app.storage.narrative_ops_repository import get_generated_narrative

    # Load narrative data
    narrative = get_generated_narrative(narrative_id)
    if not narrative:
        narrative = {"id": narrative_id, "label": f"Narrative #{narrative_id}"}

    # Get or generate brief
    try:
        brief = generate_brief(narrative_id)
    except Exception as exc:
        logger.warning("Brief generation failed for narrative %d: %s", narrative_id, exc)
        brief = {
            "narrative_id": narrative_id,
            "executive_summary": f"Brief generation failed: {exc}",
            "threat_assessment": narrative.get("risk_level", "UNKNOWN"),
            "key_actors": [],
            "spread_pattern": "Not available.",
            "recommended_action": "Manual review required.",
            "counter_narrative_angle": "To be determined.",
        }

    html_content = _build_html(
        brief,
        narrative,
        export_lineage_report(target_type="narrative", target_id=str(narrative_id)),
    )

    if output_path:
        Path(output_path).write_text(html_content, encoding="utf-8")
        logger.info("HTML brief written to %s", output_path)

    return html_content


def export_brief_pdf(narrative_id: int, output_path: str | Path | None = None) -> bytes:
    """Generate a PDF intelligence brief for the given narrative.

    Requires: pip install weasyprint>=60

    Args:
        narrative_id: The ID of the narrative to generate a brief for.
        output_path: If provided, also writes the PDF to this path.

    Returns:
        PDF content as bytes.
    """
    try:
        from weasyprint import HTML as WeasyprintHTML
    except ImportError as exc:
        raise RuntimeError(
            "weasyprint is required for PDF export. Install it: pip install weasyprint>=60"
        ) from exc
    except Exception as exc:
        raise RuntimeError(
            "PDF export is unavailable on this Windows environment because WeasyPrint system libraries are missing. "
            "Use the HTML brief fallback or install the required GTK/Pango runtime."
        ) from exc

    html_content = export_brief_html(narrative_id)
    try:
        pdf_bytes = WeasyprintHTML(string=html_content).write_pdf()
    except OSError as exc:
        raise RuntimeError(
            "PDF export is unavailable on this Windows environment because WeasyPrint system libraries are missing. "
            "Use the HTML brief fallback or install the required GTK/Pango runtime."
        ) from exc

    if output_path:
        Path(output_path).write_bytes(pdf_bytes)
        logger.info("PDF brief written to %s (%d bytes)", output_path, len(pdf_bytes))

    return pdf_bytes
