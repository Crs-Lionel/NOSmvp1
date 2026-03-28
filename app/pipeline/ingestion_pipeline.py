"""Ingestion pipeline — orchestrates concurrent data collection.

Upgrades in this version:
  1. Entity extraction at ingest time (wired into post-collection step)
  2. Data lineage JSON stamped on every event at collection time
  3. Source reliability counters incremented per run
  4. Adaptive collection frequency — velocity spike shortens poll interval
  5. CIB scan triggered after each ingestion run
"""

import asyncio
import json
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from app.services.source_registry import get_sources
from app.services.collector_loader import load_collector
from app.config.settings import get_settings
from app.services.logger import get_logger
from app.services.tracing import trace_span
from app.services.source_reliability import record_published
from app.storage.run_history_repository import record_collector_run
from app.storage.lineage_repository import record_lineage, OP_INGEST

logger = get_logger("ingestion_pipeline")

# Adaptive frequency thresholds
_VELOCITY_HIGH = 2.0   # 2x normal → tighten collection
_VELOCITY_LOW = 0.5    # 0.5x normal → relax collection


def _current_velocity() -> float:
    """Return current narrative velocity without crashing if DB is cold."""
    try:
        from app.intelligence.narrative_velocity import detect_velocity
        return float(detect_velocity())
    except Exception:
        return 1.0


def _adaptive_max_workers(settings, velocity: float) -> int:
    """Scale worker count based on narrative velocity."""
    base = settings.collector_max_workers
    if velocity >= _VELOCITY_HIGH:
        return min(base * 2, 16)   # double workers on spike
    if velocity <= _VELOCITY_LOW:
        return max(base // 2, 2)   # halve workers during quiet period
    return base


def _build_lineage(source_name: str, collected_at: str) -> str:
    """Build a lineage JSON blob to stamp on each collected event."""
    settings = get_settings()
    return json.dumps(
        {
            "source": source_name,
            "collected_at": collected_at,
            "pipeline_steps": ["ingest", "clean", "dedup", "embed", "label"],
            "embedding_model": settings.embedding_model_name,
            "schema_version": 14,
        },
        separators=(",", ":"),
    )


def _stamp_lineage(source_name: str) -> None:
    """Stamp lineage on the most recently ingested events from this source."""
    try:
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres
        ph = "%s" if is_postgres() else "?"
        lineage = _build_lineage(source_name, datetime.now(timezone.utc).isoformat())
        conn = connect()
        try:
            execute(
                conn,
                f"""
                UPDATE narrative_events
                SET lineage = {ph}
                WHERE source = {ph} AND lineage IS NULL
                ORDER BY created_at DESC
                LIMIT 200
                """,
                (lineage, source_name),
            )
            conn.commit()
        finally:
            return_connection(conn)
    except Exception as exc:
        logger.debug("Lineage stamp failed for %s: %s", source_name, exc)


def _extract_entities_for_source(source_name: str) -> int:
    """Run entity extraction on recent events from this source that lack entities."""
    try:
        from app.services.entity_extractor import extract_entities
        from app.storage.entity_repository import upsert_entity, record_mention
        from app.storage.db_provider import connect, return_connection
        from app.storage.sql_backend import execute, is_postgres
        ph = "%s" if is_postgres() else "?"
        conn = connect()
        rows = []
        try:
            rows = execute(
                conn,
                f"""
                SELECT e.event_id, e.title, e.content
                FROM narrative_events e
                WHERE e.source = {ph}
                  AND NOT EXISTS (
                      SELECT 1 FROM entity_mentions em WHERE em.event_id = e.event_id
                  )
                ORDER BY e.created_at DESC
                LIMIT 100
                """,
                (source_name,),
            ).fetchall()
        finally:
            return_connection(conn)

        count = 0
        for row in rows:
            row = dict(row)
            text = f"{row.get('title', '')} {row.get('content', '')}".strip()
            if not text:
                continue
            try:
                entities = extract_entities(text)
                for ent in entities:
                    entity_id = upsert_entity(
                        name=ent["text"],
                        entity_type=ent["type"],
                        normalized=ent.get("normalized", ent["text"]),
                    )
                    if entity_id:
                        record_mention(
                            event_id=row["event_id"],
                            entity_id=entity_id,
                            context=text[:200],
                        )
                        count += 1
            except Exception:
                continue

        return count
    except Exception as exc:
        logger.debug("Entity extraction failed for %s: %s", source_name, exc)
        return 0


def run_ingestion():
    settings = get_settings()
    sources = get_sources()

    # Adaptive worker count based on current velocity
    velocity = _current_velocity()
    max_workers = _adaptive_max_workers(settings, velocity)

    if velocity >= _VELOCITY_HIGH:
        logger.info(
            "Velocity spike detected (%.2f×) — scaling to %d workers",
            velocity, max_workers,
        )
    elif velocity <= _VELOCITY_LOW:
        logger.info(
            "Low velocity (%.2f×) — reducing to %d workers",
            velocity, max_workers,
        )

    logger.info("Starting ingestion for %s sources (workers=%d)", len(sources), max_workers)

    # Collectors registered in _CHAIN_REGISTRY use the multi-tier chain path.
    # All other collectors fall through to the legacy run_collector() path.
    chain_names = set(_CHAIN_REGISTRY.keys())

    tasks = []
    results = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        for s in sources:
            name = s["name"]
            if name in chain_names:
                # Use multi-tier collector chain (T1→T2→T3→T4 with circuit breakers)
                logger.info("Scheduling chain collector: %s", name)
                tasks.append((name, executor.submit(run_collector_chain, name)))
            else:
                collector = load_collector(name)
                if collector is None:
                    logger.warning("Collector not implemented: %s", name)
                    continue
                logger.info("Scheduling collector: %s", name)
                tasks.append((name, executor.submit(run_collector, name, collector)))

        for name, task in tasks:
            results.append(task.result())

    # Post-ingestion: entity extraction + lineage + reliability per source
    for result in results:
        if result["status"] == "success":
            name = result["name"]
            _stamp_lineage(name)
            entity_count = _extract_entities_for_source(name)
            if entity_count:
                logger.info("Extracted %d entity mentions from %s", entity_count, name)

    # CIB scan over recent events
    try:
        from app.intelligence.cib_detector import run_cib_scan
        cib_result = run_cib_scan(hours_back=3)
        logger.info("CIB scan: %s", cib_result)
    except Exception as exc:
        logger.debug("CIB scan skipped: %s", exc)

    logger.info("Ingestion complete")
    return {
        "total_sources": len(sources),
        "scheduled_sources": len(tasks),
        "successful_sources": sum(1 for r in results if r["status"] == "success"),
        "failed_sources": sum(1 for r in results if r["status"] == "failed"),
        "velocity": velocity,
        "adaptive_workers": max_workers,
        "results": results,
    }


async def run_ingestion_async() -> dict:
    """Async wrapper — runs blocking ingestion without blocking FastAPI event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, run_ingestion)


def run_collector(name: str, collector) -> dict:
    started_at = datetime.now(timezone.utc)
    try:
        with trace_span(f"collector.{name}"):
            logger.info("Running collector: %s", name)
            collector()
        finished_at = datetime.now(timezone.utc)
        record_collector_run(name, "success", started_at, finished_at)
        record_published(name)
        record_lineage(
            source_type="collector",
            source_id=name,
            target_type="collector_run",
            target_id=f"{name}:{finished_at.isoformat()}",
            operation=OP_INGEST,
        )
        return {"name": name, "status": "success"}
    except Exception as exc:
        finished_at = datetime.now(timezone.utc)
        error_message = str(exc)[:500] or "Collector execution failed"
        record_collector_run(name, "failed", started_at, finished_at, error_message)
        logger.exception("Collector failed: %s", name)
        return {"name": name, "status": "failed", "error": error_message}


# ── Multi-tier chain runners ────────────────────────────────────────────────

# Registry: collector name → callable that returns the MultiTierCollector chain.
# Lazy-loaded so import errors in optional deps don't break the whole pipeline.
_CHAIN_REGISTRY: dict[str, str] = {
    "twitter":    "app.collectors.twitter_collector:TWITTER_CHAIN",
}


def _load_chain(module_attr: str):
    """Import 'module.path:ATTR_NAME' and return the object."""
    module_path, attr = module_attr.rsplit(":", 1)
    import importlib
    mod = importlib.import_module(module_path)
    return getattr(mod, attr)


def run_collector_chain(name: str) -> dict:
    """Run a named MultiTierCollector chain, persist events, return run stats."""
    from app.storage.database import insert_event as _insert
    chain_ref = _CHAIN_REGISTRY.get(name)
    if chain_ref is None:
        return {"name": name, "status": "skipped", "reason": "no chain registered"}

    started_at = datetime.now(timezone.utc)
    try:
        with trace_span(f"chain.{name}"):
            chain  = _load_chain(chain_ref)
            events = chain.collect()
            for ev in events:
                # Tag collection_tier into the lineage blob if not already done.
                ev.setdefault("metadata", {})
                tier = ev.get("collection_tier", 0)
                src  = ev.get("collection_source", name)
                ev["metadata"].setdefault("collection_tier",   tier)
                ev["metadata"].setdefault("collection_source", src)
                _insert(ev)

            tier_summary = {}
            for ev in events:
                t = ev.get("collection_tier", 0)
                tier_summary[t] = tier_summary.get(t, 0) + 1

        finished_at = datetime.now(timezone.utc)
        record_collector_run(name, "success", started_at, finished_at)
        record_published(name)
        logger.info(
            "Chain [%s] collected %d events | tier breakdown: %s",
            name, len(events), tier_summary,
        )
        return {
            "name":         name,
            "status":       "success",
            "total_events": len(events),
            "tier_summary": tier_summary,
        }
    except Exception as exc:
        finished_at = datetime.now(timezone.utc)
        error_msg   = str(exc)[:500] or "Chain execution failed"
        record_collector_run(name, "failed", started_at, finished_at, error_msg)
        logger.exception("Chain failed: %s", name)
        return {"name": name, "status": "failed", "error": error_msg}


def chain_status() -> list[dict]:
    """Return health status of all registered chains (for monitoring/dashboard)."""
    rows = []
    for name, ref in _CHAIN_REGISTRY.items():
        try:
            chain = _load_chain(ref)
            rows.extend(chain.status())
        except Exception as exc:
            rows.append({"name": name, "error": str(exc)})
    return rows
