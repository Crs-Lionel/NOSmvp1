"use client";

import { useState } from "react";
import Link from "next/link";
import { Button, Card, HTMLSelect, Tag } from "@blueprintjs/core";
import { workspaceClient } from "@/lib/clients";
import type { ActorListItem, ActorsPayload } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";

const ACTOR_TYPES = ["ALL", "PERSON", "ORG", "STATE", "MEDIA", "ACCOUNT"] as const;
type ActorTypeFilter = (typeof ACTOR_TYPES)[number];

function riskFromScore(score?: number): string {
  if (score == null) return "UNKNOWN";
  if (score >= 0.75) return "CRITICAL";
  if (score >= 0.5) return "HIGH";
  if (score >= 0.25) return "MEDIUM";
  return "LOW";
}

function scoreTone(score?: number): "danger" | "warn" | "neutral" {
  if (score == null) return "neutral";
  if (score >= 0.75) return "danger";
  if (score >= 0.5) return "warn";
  return "neutral";
}

function RiskBar({ score }: { score?: number }) {
  const pct = score != null ? Math.min(score * 100, 100) : 0;
  const color = pct >= 75 ? "bg-nos-red" : pct >= 50 ? "bg-nos-orange" : pct >= 25 ? "bg-nos-yellow" : "bg-nos-green";

  return (
    <div className="flex items-center gap-2 text-xs">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-shell-elevated/80">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="tabular-nums text-shell-muted">{score != null ? score.toFixed(2) : "n/a"}</span>
    </div>
  );
}

export default function ActorsPage() {
  const [typeFilter, setTypeFilter] = useState<ActorTypeFilter>("ALL");
  const [orderBy, setOrderBy] = useState<"risk_score" | "last_seen">("risk_score");

  const query = useClientQuery<ActorsPayload>(
    ["actors", typeFilter, orderBy],
    () => workspaceClient.getActorsByType(80, orderBy, typeFilter === "ALL" ? undefined : typeFilter)
  );

  const actors = query.data?.actors ?? [];
  const critCount = actors.filter((a) => (a.risk_score ?? 0) >= 0.75).length;
  const highCount = actors.filter((a) => (a.risk_score ?? 0) >= 0.5 && (a.risk_score ?? 0) < 0.75).length;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Intelligence Registry"
        title="Actor Board"
        description="Review tracked people, organizations, states, and accounts by risk pressure, recent activity, and narrative exposure."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Filter" value={typeFilter} />
            <HeroChip label="Critical" value={String(critCount)} tone="danger" />
            <HeroChip label="Sort" value={orderBy.replace("_", " ")} tone="warn" />
          </div>
        }
      />

      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
        <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">
          <div className="flex flex-wrap gap-2">
            {ACTOR_TYPES.map((t) => (
              <Button
                key={t}
                minimal={typeFilter !== t}
                intent={typeFilter === t ? "primary" : "none"}
                className="rounded-full"
                onClick={() => setTypeFilter(t)}
              >
                {t}
              </Button>
            ))}
          </div>
          <HTMLSelect
            value={orderBy}
            onChange={(e) => setOrderBy(e.target.value as typeof orderBy)}
            options={[
              { label: "Sort: Risk Score", value: "risk_score" },
              { label: "Sort: Last Seen", value: "last_seen" },
            ]}
          />
        </div>
      </Card>

      {query.isLoading && <LoadingState label="Loading actors..." />}
      {(query.error || (!query.isLoading && !query.data)) && <ErrorState message="Unable to load actor registry." />}

      {query.data ? (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <MetricCard label="Total Actors" value={query.data.count} />
            <MetricCard label="Critical Risk" value={critCount} />
            <MetricCard label="High Risk" value={highCount} />
            <MetricCard label="Showing" value={query.data.actors.length} detail={typeFilter !== "ALL" ? typeFilter : undefined} />
          </div>

          <SectionCard
            title="Actor Registry"
            kicker={`${query.data.actors.length} actors`}
            aside={
              <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
                Investigation Ready
              </Tag>
            }
          >
            <div className="space-y-2">
              {query.data.actors.length === 0 ? (
                <p className="text-sm text-shell-muted">
                  No actors match the selected filter. Run the ontology inference pipeline to populate the registry.
                </p>
              ) : (
                query.data.actors.map((actor: ActorListItem) => {
                  const risk = riskFromScore(actor.risk_score);
                  const tone = scoreTone(actor.risk_score);
                  return (
                    <Link
                      key={actor.id}
                      href={`/actors/${encodeURIComponent(actor.id)}`}
                      className="grid gap-3 rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4 transition hover:bg-shell-elevated/80 md:grid-cols-[90px_1fr_auto]"
                    >
                      <div className="flex items-start md:items-center">
                        <Tag minimal className="rounded-lg border border-shell-border/60 bg-shell-panel/90 px-2 py-1 text-[10px] uppercase tracking-wide text-shell-muted">
                          {actor.actor_type || "UNKNOWN"}
                        </Tag>
                      </div>

                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="truncate text-sm font-semibold leading-snug text-shell-ink">
                            {actor.label || actor.id}
                          </p>
                          <StatusBadge label={risk} tone={tone} />
                        </div>
                        <div className="mt-1.5 flex flex-wrap gap-3 text-xs text-shell-muted">
                          {actor.narrative_count != null ? <span>{actor.narrative_count} narratives</span> : null}
                          {actor.last_seen ? (
                            <span>
                              Last{" "}
                              {new Date(actor.last_seen).toLocaleDateString(undefined, {
                                month: "short",
                                day: "numeric",
                              })}
                            </span>
                          ) : null}
                          <span className="text-shell-accent/80">Open profile</span>
                        </div>
                      </div>

                      <div className="flex flex-col items-start gap-2 md:items-end">
                        <RiskBar score={actor.risk_score} />
                      </div>
                    </Link>
                  );
                })
              )}
            </div>
          </SectionCard>
        </>
      ) : null}
    </div>
  );
}
