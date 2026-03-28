from __future__ import annotations

import json
import textwrap
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from app.dashboard import data as dashboard_data
from app.services.demo_storyboards import get_demo_storyboards
from app.services.trust_scorecards import get_trust_scorecards


CANVAS = (1600, 900)
BG = "#0f172a"
PANEL = "#111827"
CARD = "#1f2937"
TEXT = "#e5e7eb"
MUTED = "#94a3b8"
ACCENT = "#38bdf8"
GOOD = "#22c55e"
WARN = "#f59e0b"
BAD = "#ef4444"


def _font(size: int, *, bold: bool = False):
    candidates = [
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


TITLE_FONT = _font(38, bold=True)
SECTION_FONT = _font(24, bold=True)
BODY_FONT = _font(18)
SMALL_FONT = _font(15)
METRIC_FONT = _font(30, bold=True)


def _wrap(text: str, width: int) -> list[str]:
    return textwrap.wrap(str(text or ""), width=width) or [""]


def _metric_card(draw: ImageDraw.ImageDraw, *, box, label: str, value: str, tone: str = "accent"):
    x1, y1, x2, y2 = box
    fill = {
        "accent": CARD,
        "good": "#052e16",
        "warn": "#3f2f0c",
        "bad": "#3b0a0a",
    }.get(tone, CARD)
    draw.rounded_rectangle(box, radius=18, fill=fill)
    draw.text((x1 + 18, y1 + 14), label, fill=MUTED, font=SMALL_FONT)
    draw.text((x1 + 18, y1 + 44), value, fill=TEXT, font=METRIC_FONT)


def _draw_bullets(draw: ImageDraw.ImageDraw, *, x: int, y: int, lines: list[str], width: int) -> int:
    cursor = y
    for line in lines:
        wrapped = _wrap(line, width)
        for idx, part in enumerate(wrapped):
            prefix = "- " if idx == 0 else "  "
            draw.text((x, cursor), prefix + part, fill=TEXT, font=BODY_FONT)
            cursor += 28
        cursor += 4
    return cursor


def _narrative_title(row: dict) -> str:
    return (
        row.get("narrative_title")
        or (row.get("parsed_label") or {}).get("narrative_title")
        or f"Narrative {row.get('id', '?')}"
    )


def _summary_context() -> dict:
    narratives = dashboard_data.load_stored_narratives(limit=20)
    nti_scores = dashboard_data.load_nti_scores(limit=100)
    approvals = dashboard_data.load_approval_queue(limit=20)
    deployments = dashboard_data.load_recent_deployments(limit=20)
    runtime_capabilities = dashboard_data.load_runtime_capabilities()
    trust = get_trust_scorecards()
    trajectories = dashboard_data.load_narrative_trajectories()
    top_narrative = narratives[0] if narratives else {}
    top_trajectory = [
        row for row in trajectories
        if str(row.get("narrative_id")) == str(top_narrative.get("id"))
    ]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "narratives": narratives,
        "nti_scores": nti_scores,
        "approvals": approvals,
        "deployments": deployments,
        "runtime_capabilities": runtime_capabilities,
        "trust": trust,
        "top_narrative": top_narrative,
        "top_trajectory": top_trajectory,
    }


def _story_payload(storyboard: str, ctx: dict) -> tuple[list[tuple[str, str, str]], list[str]]:
    top = ctx["top_narrative"] or {}
    top_title = _narrative_title(top)
    approvals = ctx["approvals"]
    deployments = ctx["deployments"]
    trust = ctx["trust"].get("summary", {})
    catalog = ctx["runtime_capabilities"].get("catalog_summary", {})
    top_traj = ctx["top_trajectory"]
    if storyboard == "Command story":
        metrics = [
            ("Top Narrative", top_title[:26], "accent"),
            ("NTI Rows", str(len(ctx["nti_scores"])), "accent"),
            ("Pending Reviews", str(len(approvals)), "warn"),
            ("Deployments", str(len(deployments)), "good"),
        ]
        bullets = [
            f"Decision surface centered on {_narrative_title(top)} with ranked urgency and next-step guidance.",
            "Command stage exposes freshness, trust, and operator direction before deeper investigation.",
            "Workflow navigation, bookmarks, and mission presets are now part of the operating shell.",
        ]
    elif storyboard == "Investigation story":
        metrics = [
            ("Narrative", top_title[:26], "accent"),
            ("Evidence Matches", str(top.get("cluster_size") or 0), "accent"),
            ("Trajectories", str(len(top_traj)), "good" if top_traj else "warn"),
            ("Confidence", f"{float(top.get('confidence') or 0):.0%}", "accent"),
        ]
        bullets = [
            "Case file now ties evidence, chronology, source provenance, actor linkage, and campaign context to one selected narrative.",
            "Analyst annotations, snapshots, quick briefs, and traceability are available inside the investigation workspace.",
            "Priority drivers and escalation logic are visible alongside raw signal evidence.",
        ]
    elif storyboard == "Response story":
        metrics = [
            ("Assets Pending", str(len(approvals)), "warn" if approvals else "good"),
            ("Ready Channels", str(catalog.get("deployment_channels_ready", 0)), "good"),
            ("Catalog Formats", str(len(ctx["runtime_capabilities"].get("deployment_channels", []))), "accent"),
            ("Policy Gates", "Active", "accent"),
        ]
        bullets = [
            "Response workspace includes strategy templates, asset evaluation, factual review, and governance markers.",
            "Approval queue now surfaces grounding score, hallucination risk, lineage, and model verification on demand.",
            "Deployment preflight, channel fit, dead letters, audit events, rollback, and suspend controls are part of the live workflow.",
        ]
    elif storyboard == "Outcome story":
        metrics = [
            ("Deployments", str(len(deployments)), "accent"),
            ("Trajectory Points", str(len(top_traj)), "good" if top_traj else "warn"),
            ("Trust Healthy", str(trust.get("healthy", 0)), "good"),
            ("Trust Blocked", str(trust.get("blocked", 0)), "bad" if trust.get("blocked", 0) else "good"),
        ]
        bullets = [
            "Outcome review now distinguishes observed change, inferred contribution, and insufficient data.",
            "Effectiveness summaries are available by channel, format, and strategy with normalized telemetry metrics.",
            "Baseline comparison and next-step guidance close the loop back into future response recommendations.",
        ]
    else:
        metrics = [
            ("Catalog Sources", str(catalog.get("total_sources", 0)), "accent"),
            ("Ready Sources", str(catalog.get("ready_sources", 0)), "good"),
            ("Ready Channels", str(catalog.get("deployment_channels_ready", 0)), "good"),
            ("Trust Workflows", str(trust.get("workflow_count", 0)), "accent"),
        ]
        bullets = [
            "System console is fully isolated from analyst flow and now shows capability, trust, and connector readiness scorecards.",
            "Governance visibility includes retention, audit export, compliance notes, and claim-readiness support artifacts.",
            "Operational packaging is now backed by a catalog, proof points, mission templates, and demo storyboard inventory.",
        ]
    return metrics, bullets


def _render_storyboard(output_path: Path, *, storyboard: str, purpose: str, metrics, bullets, generated_at: str):
    image = Image.new("RGB", CANVAS, BG)
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle((30, 30, 1570, 870), radius=28, fill=PANEL)
    draw.text((70, 70), "Narrative OS", fill=ACCENT, font=TITLE_FONT)
    draw.text((70, 122), storyboard, fill=TEXT, font=SECTION_FONT)

    subtitle_y = 166
    for line in _wrap(purpose, 90):
        draw.text((70, subtitle_y), line, fill=MUTED, font=BODY_FONT)
        subtitle_y += 28

    card_y = 250
    card_w = 335
    gap = 20
    for index, (label, value, tone) in enumerate(metrics):
        x1 = 70 + index * (card_w + gap)
        _metric_card(draw, box=(x1, card_y, x1 + card_w, 390), label=label, value=str(value), tone=tone)

    draw.text((70, 440), "What This Asset Shows", fill=TEXT, font=SECTION_FONT)
    _draw_bullets(draw, x=80, y=486, lines=bullets, width=92)

    draw.text((70, 720), "Generated Asset Notes", fill=TEXT, font=SECTION_FONT)
    note_lines = [
        "This board was generated from the live NOS runtime and curated for presentation/demo use.",
        "It is intended to replace the remaining manual screenshot gap with reproducible repo-backed demo assets.",
    ]
    _draw_bullets(draw, x=80, y=766, lines=note_lines, width=92)
    draw.text((70, 840), f"Generated: {generated_at[:19]} UTC", fill=MUTED, font=SMALL_FONT)

    image.save(output_path)


def build_demo_asset_pack(output_dir: str | Path) -> dict:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    storyboards = get_demo_storyboards().get("storyboards", [])
    ctx = _summary_context()
    manifest = {
        "generated_at": ctx["generated_at"],
        "asset_count": 0,
        "assets": [],
    }

    for storyboard in storyboards:
        name = storyboard["storyboard"]
        slug = name.lower().replace(" ", "_")
        file_name = f"{slug}.png"
        metrics, bullets = _story_payload(name, ctx)
        _render_storyboard(
            out_dir / file_name,
            storyboard=name,
            purpose=storyboard.get("purpose", ""),
            metrics=metrics,
            bullets=bullets,
            generated_at=ctx["generated_at"],
        )
        story_json = {
            "storyboard": name,
            "purpose": storyboard.get("purpose"),
            "capture_targets": storyboard.get("capture_targets", []),
            "required_signals": storyboard.get("required_signals", []),
            "asset_file": file_name,
        }
        (out_dir / f"{slug}.json").write_text(json.dumps(story_json, indent=2), encoding="utf-8")
        manifest["assets"].append(story_json)

    manifest["asset_count"] = len(manifest["assets"])
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
