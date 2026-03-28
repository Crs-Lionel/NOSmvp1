"use client";

import Link from "next/link";
import { workspaceClient } from "@/lib/clients";
import type { NtiListPayload, NtiScoreEntry } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";

function riskTone(score: number): "danger" | "warn" | "neutral" {
  if (score >= 75) return "danger";
  if (score >= 50) return "warn";
  return "neutral";
}

function riskLabel(score: number): string {
  if (score >= 75) return "CRITICAL";
  if (score >= 50) return "HIGH";
  if (score >= 25) return "MEDIUM";
  return "LOW";
}

function ScoreBar({ score }: { score: number }) {
  const pct = Math.min(score, 100);
  const color =
    pct >= 75
      ? "bg-nos-red"
      : pct >= 50
        ? "bg-nos-orange"
        : pct >= 25
          ? "bg-nos-yellow"
          : "bg-nos-green";
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-24 overflow-hidden rounded-full bg-shell-elevated/80">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs tabular-nums text-shell-muted">{score.toFixed(1)}</span>
    </div>
  );
}

export default function NtiScoresPage() {
  const query = useClientQuery<NtiListPayload | NtiScoreEntry[]>(["nti", "scores", "list"], () =>
    workspaceClient.getNtiScores()
  );

  const raw = query.data;
  const entries: NtiScoreEntry[] = Array.isArray(raw)
    ? raw
    : (raw?.scores ?? raw?.items ?? []);

  const critCount = entries.filter((e) => e.composite_score >= 75).length;
  const highCount = entries.filter((e) => e.composite_score >= 50 && e.composite_score < 75).length;
  const avgScore =
    entries.length > 0
      ? entries.reduce((sum, e) => sum + e.composite_score, 0) / entries.length
      : 0;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Threat Intelligence"
        title="NTI Leaderboard"
        description="Rank live narratives by composite threat pressure and review the highest-risk items first."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Scored" value={String(entries.length)} />
            <HeroChip label="Critical" value={String(critCount)} tone="danger" />
            <HeroChip label="Avg" value={entries.length ? avgScore.toFixed(1) : "0.0"} tone="warn" />
          </div>
        }
      />

      {query.isLoading && <LoadingState label="Loading NTI scores..." />}
      {query.error && !query.isLoading && (
        <ErrorState message="Unable to load NTI scores. Ensure the NTI pipeline has run." />
      )}

      {!query.isLoading && !query.error && (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <MetricCard label="Scored Narratives" value={entries.length} />
            <MetricCard label="Critical (>=75)" value={critCount} />
            <MetricCard label="High (>=50)" value={highCount} />
            <MetricCard label="Average Score" value={entries.length ? avgScore.toFixed(1) : "-"} />
          </div>

          <SectionCard title="NTI Scores" kicker={`${entries.length} narratives scored`}>
            {entries.length === 0 ? (
              <div className="space-y-3">
                <p className="text-sm text-shell-muted">
                  No NTI scores found. Run the NTI pipeline to populate scores.
                </p>
                <p className="text-xs text-shell-muted">
                  From Admin - "Replay NTI Scoring" or{" "}
                  <code className="rounded bg-shell-panel/90 px-1 py-0.5 text-shell-accent">
                    POST /api/v1/admin/nti/replay
                  </code>
                </p>
              </div>
            ) : (
              <div className="space-y-2">
                {[...entries]
                  .sort((a, b) => b.composite_score - a.composite_score)
                  .map((e, i) => (
                    <Link
                      key={e.narrative_id}
                      href={`/narratives/${e.narrative_id}/investigate`}
                      className="flex items-center gap-4 rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3 transition hover:bg-shell-elevated/80"
                    >
                      <div className="w-7 shrink-0 text-right">
                        <span className="text-xs tabular-nums text-shell-muted/60">{i + 1}</span>
                      </div>

                      <NtiScoreRing score={e.composite_score} size="sm" />

                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-semibold leading-snug text-shell-ink">
                          {e.narrative_title || `Narrative ${e.narrative_id}`}
                        </p>
                        <div className="mt-1 flex flex-wrap gap-3 text-xs text-shell-muted">
                          {e.computed_at && (
                            <span>
                              Scored{" "}
                              {new Date(e.computed_at).toLocaleDateString(undefined, {
                                month: "short",
                                day: "numeric",
                              })}
                            </span>
                          )}
                          {e.confidence != null && (
                            <span>Confidence {(e.confidence * 100).toFixed(0)}%</span>
                          )}
                        </div>
                      </div>

                      <div className="hidden shrink-0 flex-col items-end gap-2 sm:flex">
                        <StatusBadge
                          label={e.risk_tier ?? riskLabel(e.composite_score)}
                          tone={riskTone(e.composite_score)}
                        />
                        <ScoreBar score={e.composite_score} />
                      </div>
                    </Link>
                  ))}
              </div>
            )}
          </SectionCard>
        </>
      )}
    </div>
  );
}
