"use client";

import { adminClient } from "@/lib/clients";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";
import { STALE } from "@/lib/query-client";
import type { FleetNode, FleetPayload } from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";

function nodeTone(status?: string): "success" | "danger" | "warn" | "neutral" {
  const s = status?.toLowerCase();
  if (s === "active" || s === "healthy") return "success";
  if (s === "offline" || s === "failed") return "danger";
  if (s === "degraded" || s === "upgrading") return "warn";
  return "neutral";
}

function formatUptime(seconds?: number): string {
  if (seconds == null) return "-";
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h`;
  return `${Math.floor(seconds / 86400)}d`;
}

function NodeRow({ node }: { node: FleetNode }) {
  const releaseAction = useApiActionFn(
    () => adminClient.releaseWorker(node.node_id),
    [["fleet"]],
    { success: `Worker ${node.node_id} released.` }
  );

  return (
    <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <p className="truncate text-sm font-semibold text-shell-ink">{node.node_name || node.node_id}</p>
            <StatusBadge label={node.status || "unknown"} tone={nodeTone(node.status)} />
            {node.environment && (
              <span className="rounded border border-shell-border/60 bg-shell-panel/90 px-2 py-0.5 text-[10px] uppercase tracking-wide text-shell-muted">
                {node.environment}
              </span>
            )}
          </div>
          <p className="mt-0.5 font-mono text-xs text-shell-muted/60">{node.node_id}</p>
        </div>
        <div className="flex gap-2">
          {node.nos_version && <span className="text-xs text-shell-muted">v{node.nos_version}</span>}
        </div>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="rounded-xl bg-shell-panel/90 px-3 py-2 text-center">
          <p className="text-[10px] uppercase tracking-wide text-shell-muted">CPU</p>
          <p className="mt-0.5 text-sm font-semibold text-shell-ink">
            {node.cpu_pct != null ? `${node.cpu_pct.toFixed(1)}%` : "-"}
          </p>
        </div>
        <div className="rounded-xl bg-shell-panel/90 px-3 py-2 text-center">
          <p className="text-[10px] uppercase tracking-wide text-shell-muted">Memory</p>
          <p className="mt-0.5 text-sm font-semibold text-shell-ink">
            {node.mem_mb != null ? `${Math.round(node.mem_mb)}MB` : "-"}
          </p>
        </div>
        <div className="rounded-xl bg-shell-panel/90 px-3 py-2 text-center">
          <p className="text-[10px] uppercase tracking-wide text-shell-muted">Queue</p>
          <p className="mt-0.5 text-sm font-semibold text-shell-ink">{node.queue_depth ?? "-"}</p>
        </div>
        <div className="rounded-xl bg-shell-panel/90 px-3 py-2 text-center">
          <p className="text-[10px] uppercase tracking-wide text-shell-muted">Uptime</p>
          <p className="mt-0.5 text-sm font-semibold text-shell-ink">{formatUptime(node.uptime_seconds)}</p>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-3 text-xs text-shell-muted">
          {node.active_workers != null && <span>{node.active_workers} workers</span>}
          {node.error_count != null && node.error_count > 0 && (
            <span className="text-nos-red">{node.error_count} errors</span>
          )}
          {node.last_heartbeat && (
            <span>
              Heartbeat{" "}
              {new Date(node.last_heartbeat).toLocaleTimeString(undefined, {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </span>
          )}
        </div>
        <button
          type="button"
          disabled={releaseAction.isPending || releaseAction.isSuccess}
          onClick={() => releaseAction.mutate(undefined)}
          className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-1.5 text-xs text-shell-muted transition hover:bg-shell-elevated/80 disabled:opacity-40"
        >
          {releaseAction.isPending ? "Releasing..." : "Release Worker"}
        </button>
      </div>
    </div>
  );
}

export default function FleetPage() {
  const query = useClientQuery<FleetPayload>(["fleet"], () => adminClient.getFleetStatus(), {
    staleTime: STALE.fast,
  });

  if (query.isLoading) return <LoadingState label="Loading fleet status..." />;
  if (query.error || !query.data) {
    return <ErrorState message="Fleet status unavailable. Ensure control plane is configured." />;
  }

  const { health, nodes } = query.data;
  const activeNodes = health.active_count ?? 0;
  const totalNodes = health.total_count ?? nodes.length;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Control Plane"
        title="Fleet Command Board"
        description="Track node health, worker pressure, and release actions across the registered fleet."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Active" value={String(activeNodes)} tone="success" />
            <HeroChip label="Nodes" value={String(totalNodes)} />
            <HeroChip label="Degraded" value={String(health.degraded_count ?? 0)} tone="warn" />
          </div>
        }
      />

      <div className="grid gap-4 md:grid-cols-4">
        <MetricCard label="Total Nodes" value={health.total_count ?? nodes.length} />
        <MetricCard label="Active" value={health.active_count ?? 0} />
        <MetricCard label="Degraded" value={health.degraded_count ?? 0} />
        <MetricCard label="Offline" value={health.offline_count ?? 0} />
      </div>

      {health.status && (
        <div
          className={`flex items-center gap-3 rounded-2xl border px-4 py-3 text-sm ${
            health.status === "healthy"
              ? "border-nos-green/20 bg-nos-green/20 text-nos-green"
              : health.status === "degraded"
                ? "border-shell-muted/20 bg-shell-panel/40 text-shell-ink"
                : "border-nos-red/20 bg-nos-red/20 text-nos-red"
          }`}
        >
          <span className="font-semibold uppercase tracking-wide">{health.status}</span>
          <span className="text-shell-muted">
            {health.active_count ?? 0} of {health.total_count ?? nodes.length} nodes active
          </span>
        </div>
      )}

      <SectionCard
        title="Nodes"
        kicker={`${nodes.length} registered`}
        aside={
          <div className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
            Worker Release Ready
          </div>
        }
      >
        {nodes.length === 0 ? (
          <p className="text-sm text-shell-muted">
            No nodes registered. Nodes self-register via{" "}
            <code className="rounded bg-shell-panel/90 px-1 text-shell-accent">
              POST /api/v1/control/register
            </code>
            .
          </p>
        ) : (
          <div className="space-y-3">
            {nodes.map((node) => (
              <NodeRow key={node.node_id} node={node} />
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
}

