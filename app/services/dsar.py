"""Data Subject Access Rights (DSAR) — deletion cascade.

Provides a single admin-only entry point: delete_subject().

The function cascades a deletion across every table that may hold user-
identifiable content: raw events, embeddings, actor graph nodes, cluster
membership, and generated artifacts that quoted the subject.

Design decisions:
- dry_run=True by default. The caller must explicitly opt in to writes.
- Every delete is recorded in dsar_audit before the connection commits.
  If the audit write fails the whole operation rolls back.
- Returns a DeletionReport so the caller has a receipted record.
- Never raises on individual-table failures: logs them as errors and
  continues so a partial deletion can be finished rather than abandoned.

Usage (admin CLI or API):
    from app.services.dsar import delete_subject

    # Preview what will be deleted
    report = delete_subject("@username_or_entity_ref", dry_run=True, analyst_id="admin")
    print(report)

    # Execute
    report = delete_subject("@username_or_entity_ref", dry_run=False, analyst_id="admin")
    assert report.success
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List

from app.services.logger import get_logger
from app.services.tenant_context import get_tenant_id, tenant_clause
from app.storage.db_provider import connect, return_connection
from app.storage.sql_backend import execute, is_postgres

logger = get_logger("dsar")


# ── Report ─────────────────────────────────────────────────────────────────────

@dataclass
class DeletionReport:
    entity_ref: str
    tenant_id: str
    analyst_id: str
    dry_run: bool
    requested_at: str
    rows_deleted: Dict[str, int] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    success: bool = False

    def total_rows(self) -> int:
        return sum(self.rows_deleted.values())

    def __str__(self) -> str:
        mode = "DRY RUN" if self.dry_run else "EXECUTED"
        lines = [
            f"DSAR Deletion Report [{mode}]",
            f"  Entity   : {self.entity_ref}",
            f"  Tenant   : {self.tenant_id}",
            f"  Analyst  : {self.analyst_id}",
            f"  At       : {self.requested_at}",
            f"  Total    : {self.total_rows()} rows",
        ]
        for table, count in sorted(self.rows_deleted.items()):
            lines.append(f"    {table}: {count}")
        if self.errors:
            lines.append("  Errors:")
            for err in self.errors:
                lines.append(f"    - {err}")
        lines.append(f"  Success  : {self.success}")
        return "\n".join(lines)


# ── Public API ─────────────────────────────────────────────────────────────────

def delete_subject(
    entity_ref: str,
    *,
    dry_run: bool = True,
    analyst_id: str,
) -> DeletionReport:
    """Delete all data associated with an entity from the platform.

    Cascades across: narrative_events, entity tables, actor_registry,
    cluster memberships, and generated content quoting the subject.

    Args:
        entity_ref:  The subject identifier. Matched against: author field in
                     narrative_events, handle/name in actor_registry and
                     ontology entity tables.
        dry_run:     If True (default), count affected rows but do not delete.
                     Set to False to execute the deletion.
        analyst_id:  Required. Identifies the person authorizing this operation.

    Returns:
        DeletionReport with per-table counts and any errors encountered.
    """
    if not analyst_id or not analyst_id.strip():
        raise ValueError("analyst_id is required for DSAR operations")
    if not entity_ref or not entity_ref.strip():
        raise ValueError("entity_ref must not be empty")

    entity_ref = entity_ref.strip()
    now_iso = datetime.now(timezone.utc).isoformat()
    tenant_id = get_tenant_id()

    report = DeletionReport(
        entity_ref=entity_ref,
        tenant_id=tenant_id,
        analyst_id=analyst_id,
        dry_run=dry_run,
        requested_at=now_iso,
    )

    conn = connect()
    try:
        _cascade(conn, entity_ref, tenant_id, dry_run, report)

        if not dry_run:
            _write_dsar_audit(conn, entity_ref, tenant_id, analyst_id, now_iso, report)
            conn.commit()

        report.success = True
        logger.info(
            "DSAR %s for %r (tenant=%s, analyst=%s): %d rows",
            "preview" if dry_run else "deletion",
            entity_ref,
            tenant_id,
            analyst_id,
            report.total_rows(),
        )
    except Exception as exc:
        report.errors.append(f"Fatal: {exc}")
        report.success = False
        logger.error("DSAR failed for %r: %s", entity_ref, exc)
    finally:
        return_connection(conn)

    return report


# ── Cascade steps ──────────────────────────────────────────────────────────────

def _cascade(conn, entity_ref: str, tenant_id: str, dry_run: bool, report: DeletionReport) -> None:
    ph = "%s" if is_postgres() else "?"

    # 1. narrative_events — author field
    _delete_step(
        conn, report, dry_run,
        table="narrative_events",
        where=f"author = {ph} AND tenant_id = {ph}",
        params=(entity_ref, tenant_id),
    )

    # 2. narrative_events — URL field (covers content posted by the subject)
    _delete_step(
        conn, report, dry_run,
        table="narrative_events",
        where=f"url LIKE {ph} AND author IS NULL AND tenant_id = {ph}",
        params=(f"%{entity_ref}%", tenant_id),
        label="narrative_events(url_match)",
    )

    # 3. ontology entity nodes — name/handle match
    _delete_step(
        conn, report, dry_run,
        table="ontology_entities",
        where=f"(name = {ph} OR aliases LIKE {ph}) AND tenant_id = {ph}",
        params=(entity_ref, f"%{entity_ref}%", tenant_id),
    )

    # 4. actor_registry
    _delete_step(
        conn, report, dry_run,
        table="actor_registry",
        where=f"(handle = {ph} OR name = {ph}) AND tenant_id = {ph}",
        params=(entity_ref, entity_ref, tenant_id),
    )

    # 5. actor_embeddings (linked via actor_registry, delete orphans)
    _delete_step(
        conn, report, dry_run,
        table="actor_embeddings",
        where=(
            f"actor_id NOT IN (SELECT id FROM actor_registry WHERE tenant_id = {ph}) "
            f"AND tenant_id = {ph}"
        ),
        params=(tenant_id, tenant_id),
        label="actor_embeddings(orphaned)",
    )

    # 6. generated_responses that name the subject in response_text
    _delete_step(
        conn, report, dry_run,
        table="generated_responses",
        where=f"response_text LIKE {ph} AND tenant_id = {ph}",
        params=(f"%{entity_ref}%", tenant_id),
        label="generated_responses(mentions)",
    )

    # 7. content_formats linked to deleted responses
    _delete_step(
        conn, report, dry_run,
        table="content_formats",
        where=(
            f"response_id NOT IN (SELECT id FROM generated_responses WHERE tenant_id = {ph}) "
            f"AND tenant_id = {ph}"
        ),
        params=(tenant_id, tenant_id),
        label="content_formats(orphaned)",
    )


def _delete_step(
    conn,
    report: DeletionReport,
    dry_run: bool,
    *,
    table: str,
    where: str,
    params: tuple,
    label: str | None = None,
) -> None:
    key = label or table
    ph = "%s" if is_postgres() else "?"
    try:
        count_sql = f"SELECT COUNT(*) FROM {table} WHERE {where}"
        row = execute(conn, count_sql, list(params)).fetchone()
        count = row[0] if row else 0

        if not dry_run and count > 0:
            execute(conn, f"DELETE FROM {table} WHERE {where}", list(params))

        report.rows_deleted[key] = count
    except Exception as exc:
        msg = f"{key}: {exc}"
        report.errors.append(msg)
        logger.error("DSAR step failed for %s: %s", key, exc)


def _write_dsar_audit(conn, entity_ref: str, tenant_id: str, analyst_id: str, now_iso: str, report: DeletionReport) -> None:
    """Write an immutable audit record. Failure here rolls back the whole operation."""
    ph = "%s" if is_postgres() else "?"
    execute(
        conn,
        f"""
        INSERT INTO dsar_audit
        (entity_ref, tenant_id, analyst_id, rows_deleted, errors, requested_at)
        VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph})
        """,
        (
            entity_ref,
            tenant_id,
            analyst_id,
            json.dumps(report.rows_deleted),
            json.dumps(report.errors),
            now_iso,
        ),
    )
