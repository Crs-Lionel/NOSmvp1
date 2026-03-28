"use client";

import Link from "next/link";
import { workspaceClient } from "@/lib/clients";
import type { ChannelStatus, EmptyActionRequest, SystemSummaryPayload } from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import { MetricCard } from "@/components/ui/metric-card";
import { SectionCard } from "@/components/ui/section-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";

function ChannelRow({ channel }: { channel: ChannelStatus }) {
  const name = channel.name || channel.channel_type || "unknown";
  const ready = channel.ready || channel.status === "ready" || channel.status === "LIVE";
  return (
    <div className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5 text-xs">
      <span className="text-shell-ink capitalize">{name}</span>
      <div className="flex items-center gap-2">
        {channel.error && (
          <span className="max-w-[140px] truncate text-[10px] text-nos-red">{channel.error}</span>
        )}
        <StatusBadge label={ready ? "Ready" : "Not Ready"} tone={ready ? "success" : "neutral"} />
      </div>
    </div>
  );
}

export default function SystemPage() {
  const query = useClientQuery<SystemSummaryPayload>(["ui", "system"], () =>
    workspaceClient.getSystemSummary()
  );
  const triggerAction = useApiActionFn<unknown, EmptyActionRequest>(workspaceClient.triggerPipeline, [
    ["ui", "system"],
    ["ui", "command"],
  ]);

  if (query.isLoading) return <LoadingState label="Loading system workspace..." />;
  if (query.error || !query.data) return <ErrorState message="System workspace is unavailable." />;

  const { runtime_capabilities: rt, trust, collector_runs, workers } = query.data;
  const catalog = rt.catalog_summary || {};
  const channels: ChannelStatus[] = rt.deployment_channels || [];
  const sources = rt.collector_catalog || [];
  const workerCount = Array.isArray(workers) ? workers.length : 0;
  const readyChannels = channels.filter(
    (channel) => channel.ready || channel.status === "ready" || channel.status === "LIVE"
  ).length;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Platform Posture"
        title="System Control Room"
        description="Monitor source readiness, deployment channels, trust scorecards, and ingestion health from one operational deck."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip
              label="Sources"
              value={`${catalog.ready_sources ?? 0}/${catalog.total_sources ?? sources.length}`}
              tone="success"
            />
            <HeroChip label="Channels" value={`${readyChannels}/${channels.length}`} />
            <HeroChip
              label="Workers"
              value={String(workerCount)}
              tone={workerCount > 0 ? "success" : "warn"}
            />
          </div>
        }
      />

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        <MetricCard label="DB Backend" value={rt.database_backend || "n/a"} />
        <MetricCard label="Queue" value={rt.queue_backend || "n/a"} />
        <MetricCard label="Ready Sources" value={catalog.ready_sources ?? 0} />
        <MetricCard label="Degraded" value={catalog.degraded_sources ?? 0} />
        <MetricCard label="Total Runs" value={collector_runs.summary?.total_runs ?? 0} />
      </div>

      <SectionCard title="Control Lanes" kicker="Navigate">
        <div className="grid gap-3 md:grid-cols-3">
          {[
            { href: "/system/nti", label: "NTI", detail: "Threat leaderboard and score distribution" },
            { href: "/deployments", label: "Deployments", detail: "Activation, drift, and rollout telemetry" },
            { href: "/system/proof-points", label: "Proof Points", detail: "Capability, claims, and evidence posture" },
          ].map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 px-4 py-4 transition hover:bg-shell-elevated/80"
            >
              <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Lane</p>
              <p className="mt-2 text-sm font-semibold text-shell-ink">{item.label}</p>
              <p className="mt-1 text-xs leading-relaxed text-shell-muted">{item.detail}</p>
            </Link>
          ))}
        </div>
      </SectionCard>

      <div className="flex items-center justify-between rounded-3xl border border-shell-border/60 bg-shell-panel/90 px-5 py-4">
        <div>
          <p className="text-sm font-semibold text-shell-ink">Ingestion Pipeline</p>
          <p className="mt-0.5 text-xs text-shell-muted">
            Trigger a full collect - deduplicate - embed - narrate cycle.
          </p>
        </div>
        <button
          type="button"
          disabled={triggerAction.isPending || triggerAction.isSuccess}
          onClick={() => triggerAction.mutate({})}
          className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2.5 text-sm text-shell-muted transition hover:bg-shell-elevated/80 disabled:opacity-40"
        >
          {triggerAction.isPending
            ? "Triggering..."
            : triggerAction.isSuccess
              ? "Pipeline triggered"
              : "Trigger Pipeline"}
        </button>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr_1fr]">
        <SectionCard title="Deployment Channels" kicker="Readiness">
          <div className="space-y-2">
            {channels.length === 0 ? (
              <p className="text-xs text-shell-muted/60">
                No channel data. Ensure deployment credentials are configured.
              </p>
            ) : (
              channels.map((ch, i) => <ChannelRow key={`${ch.name}-${i}`} channel={ch} />)
            )}
          </div>
        </SectionCard>

        <SectionCard title="Trust Scorecards" kicker="Policy">
          <div className="space-y-2">
            {(trust.scorecards || []).map((card) => (
              <div key={card.workflow} className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-semibold capitalize text-shell-ink">{card.workflow}</p>
                  <StatusBadge
                    label={card.status}
                    tone={
                      card.status === "healthy" || card.status === "PASS"
                        ? "success"
                        : card.status === "degraded"
                          ? "warn"
                          : card.status === "blocked"
                            ? "danger"
                            : "neutral"
                    }
                  />
                </div>
                <p className="mt-1 text-[10px] text-shell-muted">
                  Trust {card.trust_score.toFixed(2)}
                  {card.blocking_issue ? ` - ${card.blocking_issue}` : ""}
                </p>
              </div>
            ))}
            {!(trust.scorecards || []).length && (
              <p className="text-xs text-shell-muted/60">No trust scorecards recorded.</p>
            )}
          </div>
        </SectionCard>

        <SectionCard
          title="Recent Collector Runs"
          kicker="Operations"
          aside={
            <div className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
              {collector_runs.items?.length ?? 0} recent
            </div>
          }
        >
          <div className="space-y-2">
            {(collector_runs.items || []).slice(0, 10).map((item, i) => (
              <div
                key={`${item.collector_name}-${i}`}
                className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5"
              >
                <div className="flex items-center justify-between">
                  <p className="truncate text-xs font-semibold text-shell-ink">{item.collector_name}</p>
                  <StatusBadge
                    label={item.status}
                    tone={
                      item.status === "success"
                        ? "success"
                        : item.status === "failed"
                          ? "danger"
                          : "neutral"
                    }
                  />
                </div>
                <p className="mt-0.5 text-[10px] text-shell-muted">
                  {item.events_collected != null ? `${item.events_collected} events Â· ` : ""}
                  {item.finished_at
                    ? new Date(item.finished_at).toLocaleString(undefined, {
                        month: "short",
                        day: "numeric",
                        hour: "2-digit",
                        minute: "2-digit",
                      })
                    : "in progress"}
                </p>
              </div>
            ))}
          </div>
        </SectionCard>
      </div>

      {sources.length > 0 && (
        <SectionCard title="Source Catalog" kicker={`${sources.length} sources`}>
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {sources.map((src) => (
              <div
                key={src.name}
                className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs"
              >
                <span className="truncate text-shell-muted">{src.name}</span>
                <StatusBadge
                  label={src.ready ? "Ready" : src.status || "Offline"}
                  tone={src.ready ? "success" : "neutral"}
                />
              </div>
            ))}
          </div>
        </SectionCard>
      )}
    </div>
  );
}
