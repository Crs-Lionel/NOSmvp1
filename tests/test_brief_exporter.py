from app.intelligence.brief_exporter import export_brief_html


def test_export_brief_html_includes_source_provenance(monkeypatch):
    monkeypatch.setattr(
        "app.storage.narrative_ops_repository.get_generated_narrative",
        lambda narrative_id: {
            "id": narrative_id,
            "label": "Water Safety Narrative",
            "risk_level": "HIGH",
            "posts_json": [
                "Post one sample",
                "Post two sample",
            ],
            "actors_json": ["Actor A"],
            "velocity": 1.4,
            "platforms": "reddit, twitter",
        },
    )
    monkeypatch.setattr(
        "app.intelligence.analyst_brief.generate_brief",
        lambda narrative_id: {
            "narrative_id": narrative_id,
            "executive_summary": "Summary",
            "spread_pattern": "Cross-platform spread",
            "recommended_action": "Respond quickly",
            "counter_narrative_angle": "Use verified evidence",
            "posts_sample": ["Observed post alpha", "Observed post beta"],
            "sources": {
                "platforms": ["reddit", "twitter"],
                "post_count": 12,
            },
        },
    )
    monkeypatch.setattr(
        "app.storage.lineage_repository.export_lineage_report",
        lambda **kwargs: {
            "target": {"type": "narrative", "id": "42"},
            "edge_count": 3,
            "chain": [
                {"operation": "ingest", "source_type": "collector_run"},
                {"operation": "cluster", "source_type": "raw_event"},
                {"operation": "score", "source_type": "narrative"},
            ],
        },
    )

    html = export_brief_html(42)

    assert "Source Provenance" in html
    assert "Observed Posts" in html
    assert "reddit, twitter" in html
    assert "Observed post alpha" in html
    assert "Lineage Edges" in html
    assert "collector_run" in html
