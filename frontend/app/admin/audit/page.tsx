"use client";

import { useState } from "react";
import { adminClient } from "@/lib/clients";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";
import { STALE } from "@/lib/query-client";
import type { AuditEvent, AuditPayload } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";

const PAGE_SIZE = 50;

function statusTone(status?: string): "success" | "danger" | "warn" | "neutral" {
  const s = status?.toLowerCase();
  if (s === "success" || s === "allowed") return "success";
  if (s === "denied" || s === "failed" || s === "blocked") return "danger";
  if (s === "warn" || s === "degraded") return "warn";
  return "neutral";
}

function fmt(ts?: string): string {
  if (!ts) return "-";
  return new Date(ts).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export default function AuditLogPage() {
  const [offset, setOffset] = useState(0);

  const query = useClientQuery<AuditPayload>(
    ["audit", "log", offset],
    () => adminClient.getAuditLog(PAGE_SIZE, offset),
    { staleTime: STALE.realtime }
  );

  const raw = query.data;
  const events: AuditEvent[] = raw?.items ?? raw?.data ?? [];
  const total = raw?.total ?? 0;
  const totalPages = Math.ceil(total / PAGE_SIZE);
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  const successCount = events.filter((e) => e.status?.toLowerCase() === "success").length;
  const deniedCount = events.filter(
    (e) => e.status?.toLowerCase() === "denied" || e.status?.toLowerCase() === "failed"
  ).length;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Security Posture"
        title="Audit Chain"
        description="Review operator actions, access decisions, and system events through the immutable audit trail."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Events" value={String(total)} />
            <HeroChip label="Success" value={String(successCount)} tone="success" />
            <HeroChip label="Denied" value={String(deniedCount)} tone="danger" />
          </div>
        }
      />

      {query.isLoading && <LoadingState label="Loading audit log..." />}
      {query.error && !query.isLoading && (
        <ErrorState message="Unable to load audit log. Admin role required." />
      )}

      {!query.isLoading && !query.error && (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <MetricCard label="Total Events" value={total} />
            <MetricCard label="Showing" value={events.length} />
            <MetricCard label="Success" value={successCount} />
            <MetricCard label="Denied" value={deniedCount} />
          </div>

          <SectionCard
            title="Events"
            kicker={total ? `${total.toLocaleString()} total` : "0 events"}
            aside={
              <div className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
                Page {currentPage} of {Math.max(totalPages, 1)}
              </div>
            }
          >
            {events.length === 0 ? (
              <p className="text-sm text-shell-muted">
                No audit events found. Actions will appear here as the system is used.
              </p>
            ) : (
              <div className="space-y-1">
                {events.map((event, i) => (
                  <div
                    key={event.id ?? `${offset}-${i}`}
                    className="rounded-xl border border-shell-border/25 bg-shell-panel/98 px-3 py-2.5"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="w-28 shrink-0 font-mono text-[10px] tabular-nums text-shell-muted/50">
                        {fmt(event.created_at)}
                      </span>
                      <StatusBadge label={event.status || "unknown"} tone={statusTone(event.status)} />
                      {event.resource && (
                        <span className="rounded border border-shell-border/60 bg-shell-panel/90 px-2 py-0.5 text-[10px] uppercase tracking-wide text-shell-muted">
                          {event.resource}
                        </span>
                      )}
                      {event.role && <span className="text-xs text-shell-muted/60">[{event.role}]</span>}
                      <span className="min-w-0 flex-1 truncate text-xs text-shell-muted">
                        {event.actor_id || event.actor_type || "-"}
                        {event.detail ? ` - ${event.detail}` : ""}
                      </span>
                      {event.ip_address && (
                        <span className="font-mono text-[10px] text-shell-muted/40">{event.ip_address}</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {totalPages > 1 && (
              <div className="mt-4 flex items-center justify-between border-t border-shell-border/60 pt-4">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                  className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2 text-xs text-shell-muted transition hover:bg-shell-elevated/80 disabled:opacity-40"
                >
                  Previous
                </button>
                <span className="text-xs text-shell-muted">
                  Page {currentPage} of {totalPages}
                </span>
                <button
                  type="button"
                  disabled={offset + PAGE_SIZE >= total}
                  onClick={() => setOffset(offset + PAGE_SIZE)}
                  className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2 text-xs text-shell-muted transition hover:bg-shell-elevated/80 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            )}
          </SectionCard>
        </>
      )}
    </div>
  );
}
