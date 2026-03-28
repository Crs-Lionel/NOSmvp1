"use client";

import Link from "next/link";
import { useState } from "react";
import { workspaceClient } from "@/lib/clients";
import type { NarrativeListItem, NarrativesPayload } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { StatusBadge } from "@/components/ui/status-badge";
import { SectionCard } from "@/components/ui/section-card";
import { NarrativeListSkeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/error-state";
import { MetricCard } from "@/components/ui/metric-card";
import { HeroChip, PageHero } from "@/components/ui/page-hero";

const RISK_FILTERS = ["ALL", "CRITICAL", "HIGH", "MEDIUM", "LOW"] as const;
type RiskFilter = (typeof RISK_FILTERS)[number];

function ntiScore(item: NarrativeListItem): number | null {
  const s = item.nti?.composite_score ?? item.nti?.confidence ?? item.confidence;
  const n = typeof s === "number" ? s : typeof s === "string" ? parseFloat(s) : NaN;
  return isNaN(n) ? null : n;
}

export default function NarrativesPage() {
  const [activeFilter, setActiveFilter] = useState<RiskFilter>("ALL");

  const query = useClientQuery<NarrativesPayload>(
    ["ui", "narratives", activeFilter],
    () => workspaceClient.getNarrativesByRisk(60, activeFilter === "ALL" ? undefined : activeFilter)
  );

  const narratives = query.data?.narratives ?? [];
  const criticalCount = narratives.filter((item) => item.risk === "CRITICAL").length;
  const highCount = narratives.filter((item) => item.risk === "HIGH").length;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Threat Queue"
        title="Narrative Board"
        description="Triage all tracked narratives by threat score, freshness, and recommended next action."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Filter" value={activeFilter} />
            <HeroChip label="Critical" value={String(criticalCount)} tone="danger" />
            <HeroChip label="High" value={String(highCount)} tone="warn" />
          </div>
        }
      />

      <div className="flex flex-wrap gap-2">
        {RISK_FILTERS.map((f) => (
          <button
            key={f}
            type="button"
            onClick={() => setActiveFilter(f)}
            className={`rounded-full px-4 py-1.5 text-xs font-semibold uppercase tracking-[0.16em] transition ${
              activeFilter === f
                ? "bg-shell-accent text-shell-ink"
                : "bg-shell-panel/90 text-shell-muted hover:bg-shell-elevated/80 hover:text-shell-ink"
            }`}
          >
            {f}
          </button>
        ))}
      </div>

      {query.isLoading && <NarrativeListSkeleton />}
      {(query.error || (!query.isLoading && !query.data)) && (
        <ErrorState message="Unable to load narratives." />
      )}

      {query.data && (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <MetricCard label="Showing" value={query.data.narratives.length} />
            <MetricCard label="Total" value={query.data.total} />
            <MetricCard label="Critical" value={criticalCount} />
            <MetricCard label="High" value={highCount} />
          </div>

          <SectionCard
            title="Narrative Threats"
            kicker="Triage Queue"
            aside={
              <div className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
                Investigation Ready
              </div>
            }
          >
            <div className="space-y-3">
              {query.data.narratives.length === 0 && (
                <p className="text-sm text-shell-muted">No narratives match the selected filter.</p>
              )}
              {query.data.narratives.map((item) => {
                const score = ntiScore(item);
                const riskTone =
                  item.risk === "CRITICAL"
                    ? "danger"
                    : item.risk === "HIGH"
                      ? "warn"
                      : "neutral";

                return (
                  <Link
                    key={item.id}
                    href={`/narratives/${item.id}/investigate`}
                    className="grid gap-3 rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4 transition hover:bg-shell-elevated/80 md:grid-cols-[auto_1fr_auto]"
                  >
                    <NtiScoreRing score={score} size="md" />

                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold leading-snug text-shell-ink">{item.title}</h3>
                        <StatusBadge label={item.risk || "LOW"} tone={riskTone} />
                      </div>
                      {item.description && (
                        <p className="mt-1.5 line-clamp-2 text-xs text-shell-muted">{item.description}</p>
                      )}
                      <div className="mt-2 flex flex-wrap gap-3 text-xs text-shell-muted">
                        {item.velocity != null && <span>Velocity: {String(item.velocity)}</span>}
                        {item.freshness && (
                          <span>
                            Updated{" "}
                            {new Date(item.freshness).toLocaleDateString(undefined, {
                              month: "short",
                              day: "numeric",
                            })}
                          </span>
                        )}
                        {item.recommended_action && <span className="text-shell-accent">Next: {item.recommended_action}</span>}
                      </div>
                    </div>

                    <div className="flex items-center md:justify-end">
                      <span className="rounded-full bg-shell-panel/90 px-3 py-1 text-xs text-shell-muted">
                        Investigate
                      </span>
                    </div>
                  </Link>
                );
              })}
            </div>
          </SectionCard>
        </>
      )}
    </div>
  );
}

