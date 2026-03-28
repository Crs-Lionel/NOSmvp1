"use client";

import { useState } from "react";
import Link from "next/link";
import { Button, Card, Tag } from "@blueprintjs/core";
import { workspaceClient } from "@/lib/clients";
import type { DeploymentListPayload, DeploymentSummaryItem } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";

const STATUS_OPTIONS = ["ALL", "LIVE", "PENDING", "SUSPENDED", "FAILED", "ROLLED_BACK"] as const;
type StatusFilter = (typeof STATUS_OPTIONS)[number];

function statusTone(status: string): "success" | "danger" | "warn" | "neutral" {
  const s = status?.toUpperCase();
  if (s === "LIVE" || s === "DELIVERED" || s === "SUCCESS") return "success";
  if (s === "FAILED" || s === "ERROR") return "danger";
  if (s === "PENDING" || s === "QUEUED" || s === "SUSPENDED") return "warn";
  return "neutral";
}

export default function DeploymentsPage() {
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL");

  const query = useClientQuery<DeploymentListPayload | DeploymentSummaryItem[]>(
    ["deployments", "list", statusFilter],
    () => workspaceClient.getDeployments(statusFilter === "ALL" ? undefined : statusFilter, 100)
  );

  const raw = query.data;
  const deployments: DeploymentSummaryItem[] = Array.isArray(raw) ? raw : raw?.deployments ?? raw?.items ?? [];
  const total = Array.isArray(raw) ? raw.length : raw?.total ?? raw?.count ?? deployments.length;
  const liveCount = deployments.filter((d) => d.deployment_status?.toUpperCase() === "LIVE").length;
  const failedCount = deployments.filter((d) => d.deployment_status?.toUpperCase() === "FAILED").length;
  const pendingCount = deployments.filter(
    (d) => d.deployment_status?.toUpperCase() === "PENDING" || d.deployment_status?.toUpperCase() === "QUEUED"
  ).length;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Operations Ledger"
        title="Deployment Tracker"
        description="Follow rollout status, channel posture, and response delivery state across all active and historical deployments."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Filter" value={statusFilter} />
            <HeroChip label="Live" value={String(liveCount)} tone="success" />
            <HeroChip label="Failed" value={String(failedCount)} tone="danger" />
          </div>
        }
      />

      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
        <div className="flex flex-wrap gap-2">
          {STATUS_OPTIONS.map((s) => (
            <Button
              key={s}
              minimal={statusFilter !== s}
              intent={statusFilter === s ? "primary" : "none"}
              className="rounded-full"
              onClick={() => setStatusFilter(s)}
            >
              {s}
            </Button>
          ))}
        </div>
      </Card>

      {query.isLoading && <LoadingState label="Loading deployments..." />}
      {query.error && !query.isLoading ? <ErrorState message="Unable to load deployments." /> : null}

      {!query.isLoading && !query.error ? (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <MetricCard label="Total" value={total} />
            <MetricCard label="Live" value={liveCount} />
            <MetricCard label="Pending" value={pendingCount} />
            <MetricCard label="Failed" value={failedCount} />
          </div>

          <SectionCard
            title="Deployments"
            kicker={`${deployments.length} shown`}
            aside={
              <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
                Rollout Watch
              </Tag>
            }
          >
            {deployments.length === 0 ? (
              <p className="text-sm text-shell-muted">
                {statusFilter === "ALL"
                  ? "No deployments found. Approve responses and deploy to populate this view."
                  : `No deployments with status "${statusFilter}".`}
              </p>
            ) : (
              <div className="space-y-2">
                {deployments.map((d: DeploymentSummaryItem) => (
                  <Card key={d.id} className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-0">
                    <Link href={`/deployments/${d.id}`} className="grid gap-3 p-4 transition hover:bg-shell-elevated/80 md:grid-cols-[72px_1fr_auto]">
                      <div className="shrink-0 text-center">
                        <span className="text-xs font-semibold tabular-nums text-shell-muted">#{d.id}</span>
                      </div>

                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold leading-snug text-shell-ink">
                          {d.narrative_title || `Narrative ${d.narrative_id}`}
                        </p>
                        <div className="mt-1 flex flex-wrap items-center gap-2">
                          <Tag minimal className="rounded-lg border border-shell-border/60 bg-shell-panel/90 px-2 py-0.5 text-[10px] uppercase tracking-wide text-shell-muted">
                            {d.channel || "unknown"}
                          </Tag>
                          {d.response_id != null ? <span className="text-xs text-shell-muted">Response #{d.response_id}</span> : null}
                        </div>
                      </div>

                      <div className="flex flex-col items-start gap-1.5 md:items-end">
                        <StatusBadge label={d.deployment_status || "UNKNOWN"} tone={statusTone(d.deployment_status)} />
                        {d.created_at ? (
                          <span className="text-[11px] tabular-nums text-shell-muted">
                            {new Date(d.created_at).toLocaleDateString(undefined, {
                              month: "short",
                              day: "numeric",
                              year: "numeric",
                            })}
                          </span>
                        ) : null}
                      </div>
                    </Link>
                  </Card>
                ))}
              </div>
            )}
          </SectionCard>
        </>
      ) : null}
    </div>
  );
}
