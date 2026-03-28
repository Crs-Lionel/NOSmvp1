"use client";

import { useEffect } from "react";
import Link from "next/link";
import { workspaceClient } from "@/lib/clients";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { NtiSignalBreakdown } from "@/components/ui/signal-bar";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { useWorkspaceStore } from "@/store/workspace-store";
import type { DeploymentSummary, NarrativeWorkspacePayload, NtiDetailPayload } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";

function DeploymentStatusBar({
  deployments,
}: {
  deployments: DeploymentSummary[] | undefined;
}) {
  if (!deployments?.length) {
    return <p className="text-xs text-shell-muted/60">No deployments recorded yet.</p>;
  }

  const byChannel = deployments.reduce<Record<string, number>>((acc, d) => {
    const ch = d.channel || "unknown";
    acc[ch] = (acc[ch] || 0) + 1;
    return acc;
  }, {});

  return (
    <div className="space-y-3">
      {Object.entries(byChannel).map(([channel, count]) => (
        <div key={channel} className="flex items-center gap-3 text-xs">
          <span className="w-24 truncate text-shell-muted capitalize">{channel}</span>
          <div className="flex-1 overflow-hidden rounded-full bg-shell-elevated/80 h-1.5">
            <div
              className="h-full rounded-full bg-shell-accent"
              style={{ width: `${Math.min((count / deployments.length) * 100, 100)}%` }}
            />
          </div>
          <span className="w-6 text-right text-shell-ink font-semibold">{count}</span>
        </div>
      ))}
      <div className="mt-2 space-y-2">
        {deployments.slice(0, 5).map((d) => (
          <div
            key={d.id}
            className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs text-shell-muted"
          >
            <span className="capitalize">{d.channel}</span>
            <span
              className={
                d.deployment_status === "LIVE"
                  ? "text-nos-green"
                  : d.deployment_status === "FAILED"
                    ? "text-nos-red"
                    : "text-shell-muted"
              }
            >
              {d.deployment_status}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function MeasureWorkspace({ narrativeId }: { narrativeId: string }) {
  const setSelectedNarrativeId = useWorkspaceStore((s) => s.setSelectedNarrativeId);

  useEffect(() => {
    setSelectedNarrativeId(Number(narrativeId));
    return () => setSelectedNarrativeId(null);
  }, [narrativeId, setSelectedNarrativeId]);

  const outcomesQuery = useClientQuery<NarrativeWorkspacePayload>(
    ["ui", "narrative", narrativeId, "outcomes"],
    () => workspaceClient.getNarrativeWorkspace(narrativeId, "outcomes")
  );

  const ntiQuery = useClientQuery<NtiDetailPayload>(
    ["ui", "narrative", narrativeId, "nti"],
    () => workspaceClient.getNarrativeNti(narrativeId)
  );

  if (outcomesQuery.isLoading) return <LoadingState label="Loading measure workspaceâ€¦" />;
  if (outcomesQuery.error || !outcomesQuery.data)
    return <ErrorState message="Measure workspace unavailable." />;

  const { narrative, deployments, portfolio_effectiveness, recommendations, response_learnings } =
    outcomesQuery.data;
  const eff = portfolio_effectiveness || {};
  const nti = ntiQuery.data;

  return (
    <div className="space-y-5">
      {/* Header */}
      <SectionCard
        title={narrative.title}
        kicker="Measure"
        aside={
          <StatusBadge
            label={narrative.risk || "LOW"}
            tone={
              narrative.risk === "CRITICAL"
                ? "danger"
                : narrative.risk === "HIGH"
                  ? "warn"
                  : "neutral"
            }
          />
        }
      >
        <div className="mt-3 grid gap-4 md:grid-cols-3">
          <MetricCard label="Evaluated" value={eff.total_evaluated ?? 0} />
          <MetricCard
            label="Effectiveness"
            value={`${Math.round(Number(eff.effectiveness_rate || 0) * 100)}%`}
          />
          <MetricCard
            label="Avg Velocity Î”"
            value={
              eff.avg_velocity_delta != null
                ? Number(eff.avg_velocity_delta) > 0
                  ? `+${Number(eff.avg_velocity_delta).toFixed(2)}`
                  : String(Number(eff.avg_velocity_delta).toFixed(2))
                : "n/a"
            }
          />
        </div>
      </SectionCard>

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
        {/* NTI score + signal breakdown */}
        <SectionCard title="NTI Score Analysis" kicker="Threat Index">
          {ntiQuery.isLoading && <p className="text-xs text-shell-muted animate-pulse">Loading NTIâ€¦</p>}
          {nti && nti.available ? (
            <div className="space-y-5">
              <div className="flex items-center gap-4">
                <NtiScoreRing score={nti.nti_score} size="lg" />
                <div className="text-sm space-y-1">
                  <p className="text-shell-muted">
                    Tier: <span className="font-semibold text-shell-ink">{nti.tier}</span>
                  </p>
                  <p className="text-shell-muted">
                    Confidence:{" "}
                    <span className="font-semibold text-shell-ink">
                      {nti.confidence != null
                        ? `${Math.round(Number(nti.confidence) * 100)}%`
                        : "n/a"}
                    </span>
                  </p>
                  {nti.computed_at && (
                    <p className="text-xs text-shell-muted/60">
                      Scored:{" "}
                      {new Date(nti.computed_at).toLocaleString(undefined, {
                        month: "short",
                        day: "numeric",
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </p>
                  )}
                </div>
              </div>
              <NtiSignalBreakdown
                drivers={nti.drivers}
                missingSignals={nti.missing_signals}
                tier={nti.tier}
                confidence={nti.confidence}
                computedAt={nti.computed_at}
              />
            </div>
          ) : (
            nti && !nti.available && (
              <p className="text-xs text-shell-muted/60">
                No NTI score computed yet.{" "}
                <Link
                  href={`/narratives/${narrativeId}/investigate`}
                  className="text-shell-accent hover:underline"
                >
                  Run investigation pipeline first.
                </Link>
              </p>
            )
          )}
        </SectionCard>

        {/* Deployment breakdown */}
        <SectionCard title="Deployment Outcomes" kicker="Action Trace">
          <DeploymentStatusBar deployments={deployments} />
        </SectionCard>
      </div>

      {/* Recommendations + learnings */}
      {((recommendations || []).length > 0 || response_learnings?.recommended_strategy) && (
        <SectionCard title="Learnings and Next Actions" kicker="Adapt">
          <div className="space-y-4">
            {response_learnings?.recommended_strategy && (
              <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4">
                <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">
                  Recommended Next Strategy
                </p>
                <p className="mt-2 text-sm font-semibold text-shell-ink">
                  {response_learnings.recommended_strategy.strategy_id}
                </p>
                {response_learnings.recommended_strategy.confidence && (
                  <p className="mt-1 text-xs text-shell-muted">
                    Confidence: {response_learnings.recommended_strategy.confidence}
                  </p>
                )}
              </div>
            )}
            {(recommendations || []).slice(0, 5).map((rec, i) => (
              <div
                key={`${rec}-${i}`}
                className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3 text-xs text-shell-muted"
              >
                {rec}
              </div>
            ))}
          </div>
        </SectionCard>
      )}
    </div>
  );
}
