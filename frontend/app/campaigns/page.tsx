"use client";

import { workspaceClient } from "@/lib/clients";
import type { CampaignsPayload, CampaignSummary, DetectCampaignsRequest } from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { Button, Card, Tag } from "@blueprintjs/core";

function riskTier(score?: number, tier?: string): string {
  if (tier) return tier;
  if (score == null) return "LOW";
  if (score >= 0.75) return "CRITICAL";
  if (score >= 0.5) return "HIGH";
  if (score >= 0.25) return "MEDIUM";
  return "LOW";
}

function tierTone(tier: string): "danger" | "warn" | "neutral" {
  if (tier === "CRITICAL") return "danger";
  if (tier === "HIGH") return "warn";
  return "neutral";
}

export default function CampaignsPage() {
  const query = useClientQuery<CampaignsPayload>(["ui", "campaigns"], () => workspaceClient.getCampaigns());
  const detectAction = useApiActionFn<unknown, DetectCampaignsRequest>(workspaceClient.detectCampaigns, [["ui", "campaigns"]]);

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Attribution Desk"
        title="Campaign Board"
        description="Track coordinated narrative campaigns, linked actor networks, and emerging cross-platform pressure from one attribution workspace."
        aside={
          <Button intent="primary" onClick={() => detectAction.mutate({})} disabled={detectAction.isPending || detectAction.isSuccess}>
            {detectAction.isPending ? "Detecting..." : detectAction.isSuccess ? "Detection complete" : "Run Campaign Detection"}
          </Button>
        }
      />

      {query.isLoading && <LoadingState label="Loading campaigns..." />}
      {(query.error || (!query.isLoading && !query.data)) && <ErrorState message="Unable to load campaigns." />}

      {query.data ? (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <MetricCard label="Active Campaigns" value={query.data.active_campaigns} />
            <MetricCard
              label="Critical Threat"
              value={query.data.has_critical ? "YES" : "NO"}
              detail={query.data.has_critical ? "At least one CRITICAL campaign active" : undefined}
            />
            <MetricCard label="Actor Network Nodes" value={query.data.actor_network_summary?.node_count ?? 0} />
            <MetricCard label="Network Edges" value={query.data.actor_network_summary?.edge_count ?? 0} />
          </div>

          <div className="grid gap-5 xl:grid-cols-[1.4fr_0.6fr]">
            <SectionCard
              title="Active Campaigns"
              kicker="Attribution"
              aside={
                <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
                  {query.data.campaigns.length} tracked
                </Tag>
              }
            >
              <div className="space-y-3">
                {query.data.campaigns.length === 0 ? (
                  <p className="text-sm text-shell-muted">
                    No active campaigns detected. Run campaign detection to analyze recent narratives.
                  </p>
                ) : (
                  query.data.campaigns.map((c: CampaignSummary) => {
                    const tier = riskTier(c.risk_score, c.risk_tier);
                    return (
                      <Card key={c.display_id ?? String(c.id ?? c.campaign_id)} className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <h3 className="text-sm font-semibold text-shell-ink">{c.name || `Campaign ${c.display_id}`}</h3>
                            <p className="mt-0.5 text-xs capitalize text-shell-muted">{c.status?.toLowerCase()}</p>
                          </div>
                          <div className="flex items-center gap-2">
                            {c.risk_score != null ? <span className="text-xs tabular-nums text-shell-muted">Risk {c.risk_score.toFixed(2)}</span> : null}
                            <StatusBadge label={tier} tone={tierTone(tier)} />
                          </div>
                        </div>

                        {(c.platforms || []).length > 0 ? (
                          <div className="mt-3 flex flex-wrap gap-1.5">
                            {c.platforms!.slice(0, 6).map((p) => (
                              <Tag key={p} minimal className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-2.5 py-0.5 text-[10px] capitalize text-shell-muted">
                                {p}
                              </Tag>
                            ))}
                          </div>
                        ) : null}

                        {(c.top_actors || []).length > 0 ? (
                          <div className="mt-3">
                            <p className="text-[10px] uppercase tracking-wide text-shell-muted">Top Actors</p>
                            <p className="mt-1 text-xs text-shell-muted">{c.top_actors!.slice(0, 4).join(" Â· ")}</p>
                          </div>
                        ) : null}

                        <div className="mt-3 flex flex-wrap gap-4 text-xs text-shell-muted">
                          {c.narrative_count != null ? <span>{c.narrative_count} narratives</span> : null}
                          {c.first_seen ? (
                            <span>
                              Since{" "}
                              {new Date(c.first_seen).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                            </span>
                          ) : null}
                          {c.last_seen ? (
                            <span>
                              Last{" "}
                              {new Date(c.last_seen).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                            </span>
                          ) : null}
                        </div>
                      </Card>
                    );
                  })
                )}
              </div>
            </SectionCard>

            <SectionCard title="Top Actors" kicker="Network">
              {(query.data.actor_network_summary?.top_actors || []).length > 0 ? (
                <div className="space-y-2">
                  {(query.data.actor_network_summary!.top_actors || []).slice(0, 10).map((entry, i) => (
                    <Card key={`${entry.actor}-${i}`} className="bp6-card flex items-center justify-between border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs">
                      <span className="truncate text-shell-ink">{entry.actor}</span>
                      {entry.score != null ? <span className="ml-2 shrink-0 tabular-nums text-shell-muted">{entry.score.toFixed(2)}</span> : null}
                    </Card>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-shell-muted/60">No actor network data yet. Run campaign detection first.</p>
              )}
            </SectionCard>
          </div>
        </>
      ) : null}
    </div>
  );
}
