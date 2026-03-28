"use client";

import Link from "next/link";
import { useState, useMemo } from "react";
import { workspaceClient } from "@/lib/clients";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { MetricCard } from "@/components/ui/metric-card";
import { SectionCard } from "@/components/ui/section-card";
import { CommandSkeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/error-state";
import { StatusBadge } from "@/components/ui/status-badge";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { useClientQuery } from "@/lib/queries";

const TIER_CONFIG = [
  { key: "CRITICAL", color: "bg-nos-red", label: "Critical" },
  { key: "HIGH", color: "bg-nos-orange", label: "High" },
  { key: "MEDIUM", color: "bg-nos-yellow", label: "Medium" },
  { key: "LOW", color: "bg-nos-green", label: "Low" },
] as const;

function TierDistributionBar({
  threats,
}: {
  threats: Array<{ risk?: string }>;
}) {
  const total = threats.length;
  if (total === 0) return null;

  const counts = Object.fromEntries(
    TIER_CONFIG.map(({ key }) => [key, threats.filter((t) => t.risk === key).length])
  );

  return (
    <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 px-4 py-3">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-xs uppercase tracking-[0.18em] text-shell-ink">Threat Distribution</p>
        <p className="text-xs text-shell-ink">{total} total</p>
      </div>
      <div className="flex h-2 w-full overflow-hidden rounded-full">
        {TIER_CONFIG.map(({ key, color }) => {
          const pct = total ? (counts[key] / total) * 100 : 0;
          return pct > 0 ? (
            <div key={key} className={`${color} h-full`} style={{ width: `${pct}%` }} title={`${key}: ${counts[key]}`} />
          ) : null;
        })}
      </div>
      <div className="mt-2 flex flex-wrap gap-3">
        {TIER_CONFIG.map(({ key, color, label }) => (
          <div key={key} className="flex items-center gap-1.5 text-xs text-shell-ink">
            <span className={`inline-block h-2 w-2 rounded-full ${color}`} />
            {label}: {counts[key]}
          </div>
        ))}
      </div>
    </div>
  );
}

type SortKey = "nti" | "risk" | "title";
const RISK_ORDER: Record<string, number> = { CRITICAL: 0, HIGH: 1, MEDIUM: 2, LOW: 3 };

function NtiBar({ score }: { score: number | undefined | null }) {
  const pct = Math.min(Math.max(score ?? 0, 0), 100);
  const color =
    pct >= 75 ? "bg-nos-red" : pct >= 55 ? "bg-nos-orange" : pct >= 35 ? "bg-nos-yellow" : "bg-nos-green";
  return (
    <div className="flex items-center gap-2 min-w-0 w-20">
      <div className="h-1 flex-1 rounded-full bg-shell-elevated/80 overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-[10px] text-shell-ink shrink-0 tabular-nums w-7 text-right">{pct}</span>
    </div>
  );
}

export function CommandWorkspace() {
  const query = useClientQuery(["ui", "command"], () => workspaceClient.getCommandSummary());
  const [sortKey, setSortKey] = useState<SortKey>("nti");
  const [filterRisk, setFilterRisk] = useState<string | null>(null);
  const [compact, setCompact] = useState(false);
  const [showAll, setShowAll] = useState(false);

  const summary = query.data?.summary ?? {};
  const top_threats = query.data?.top_threats ?? [];
  const pending_approvals = query.data?.pending_approvals ?? [];

  const sorted = useMemo(() => {
    let list = filterRisk ? top_threats.filter((t) => t.risk === filterRisk) : [...top_threats];
    list.sort((a, b) => {
      if (sortKey === "nti") {
        const sa = a.nti?.composite_score ?? a.nti?.confidence ?? Number(a.confidence) ?? 0;
        const sb = b.nti?.composite_score ?? b.nti?.confidence ?? Number(b.confidence) ?? 0;
        return (sb as number) - (sa as number);
      }
      if (sortKey === "risk") {
        return (RISK_ORDER[a.risk] ?? 9) - (RISK_ORDER[b.risk] ?? 9);
      }
      return a.title.localeCompare(b.title);
    });
    return list;
  }, [top_threats, sortKey, filterRisk]);

  const visible = showAll ? sorted : sorted.slice(0, 10);
  const criticalThreats = top_threats.filter((item) => item.risk === "CRITICAL").slice(0, 4);
  const blockedApprovals = pending_approvals.filter((item) => item.approval_blocked).length;

  if (query.isLoading) return <CommandSkeleton />;
  if (query.error || !query.data) return <ErrorState message="Command workspace is unavailable." />;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Command Deck"
        title="Detection Board"
        description="Prioritize threats, route human review, and move operators into the next governed action."
      >
        <div className="flex flex-wrap items-center gap-2">
          <HeroChip label="Critical Queue" value={String(criticalThreats.length)} tone={criticalThreats.length > 0 ? "danger" : "neutral"} />
          <HeroChip label="Approval Blocks" value={String(blockedApprovals)} tone={blockedApprovals > 0 ? "warn" : "neutral"} />
          <HeroChip label="Trust State" value={String(summary.trust_status ?? "healthy").toUpperCase()} />
        </div>
      </PageHero>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        <MetricCard label="Narratives" value={summary.narratives_visible ?? 0} />
        <MetricCard label="Pending Approvals" value={summary.pending_approvals ?? 0} />
        <MetricCard label="Underperforming" value={summary.underperforming_strategies ?? 0} />
        <MetricCard label="Ready Sources" value={summary.ready_sources ?? 0} />
        <MetricCard label="Trust Status" value={String(summary.trust_status ?? "healthy").toUpperCase()} />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.15fr_0.85fr]">
        <TierDistributionBar threats={top_threats} />
        <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 px-4 py-3">
          <div className="flex items-center justify-between">
            <p className="text-xs uppercase tracking-[0.18em] text-shell-ink">Escalation Queue</p>
            <span className="text-[10px] text-shell-ink">{criticalThreats.length} visible</span>
          </div>
          <div className="mt-3 space-y-2">
            {criticalThreats.length > 0 ? (
              criticalThreats.map((item) => (
                <Link
                  key={item.id}
                  href={`/narratives/${item.id}/investigate`}
                  className="flex items-center gap-3 rounded-xl border border-nos-red/15 bg-nos-red/5 px-3 py-2 text-xs transition hover:bg-nos-red/10"
                >
                  <span className="font-mono text-nos-red/70">#{item.id}</span>
                  <span className="min-w-0 flex-1 truncate text-shell-ink">{item.title}</span>
                  <StatusBadge label={item.risk || "CRITICAL"} tone="danger" />
                </Link>
              ))
            ) : (
              <p className="text-xs text-shell-ink">No critical threats at the moment.</p>
            )}
          </div>
        </div>
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.3fr_0.7fr]">
        <SectionCard
          title="Top Threats"
          kicker="Detect"
          aside={
            <div className="flex items-center gap-2 flex-wrap">
              {/* Risk filter pills */}
              {TIER_CONFIG.map(({ key, label }) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setFilterRisk(filterRisk === key ? null : key)}
                  className={`rounded-full border px-2 py-0.5 text-[10px] transition-all ${
                    filterRisk === key
                      ? "border-shell-border/90 bg-shell-elevated/80 text-shell-ink"
                      : "border-shell-border/40 bg-transparent text-shell-ink hover:text-shell-ink"
                  }`}
                >
                  {label}
                </button>
              ))}

              {/* Sort select */}
              <select
                value={sortKey}
                onChange={(e) => setSortKey(e.target.value as SortKey)}
                className="rounded-lg border border-shell-border/60 bg-shell-panel/90 px-2 py-0.5 text-[10px] text-shell-ink outline-none"
              >
                <option value="nti">Sort: NTI</option>
                <option value="risk">Sort: Risk</option>
                <option value="title">Sort: Name</option>
              </select>

              {/* Compact toggle */}
              <button
                type="button"
                onClick={() => setCompact((v) => !v)}
                className={`rounded-lg border px-2 py-0.5 text-[10px] transition-all ${
                  compact
                    ? "border-shell-border/80 bg-shell-elevated/80 text-shell-ink"
                    : "border-shell-border/40 text-shell-ink hover:text-shell-ink"
                }`}
                title="Toggle compact view"
              >
                â–¤
              </button>
            </div>
          }
        >
          {compact ? (
            /* Compact rows */
            <div className="rounded-xl border border-shell-border/60 overflow-hidden">
              <div className="grid grid-cols-[40px_minmax(0,1fr)_120px_88px] gap-3 border-b border-shell-border/60 bg-shell-elevated/60 px-3 py-2 text-[10px] uppercase tracking-[0.16em] text-shell-ink">
                <span>Rank</span>
                <span>Threat</span>
                <span>NTI</span>
                <span>Risk</span>
              </div>
              {visible.map((item, idx) => {
                const score = item.nti?.composite_score ?? item.nti?.confidence ?? Number(item.confidence);
                return (
                  <Link
                    key={item.id}
                    href={`/narratives/${item.id}/investigate`}
                    className="flex items-center gap-3 px-3 py-2 text-xs border-b border-shell-border/25 last:border-0 hover:bg-shell-panel/90 transition-colors"
                  >
                    <span className="text-shell-ink tabular-nums w-5 shrink-0">{idx + 1}</span>
                    <span className="flex-1 min-w-0 truncate text-shell-ink font-medium">{item.title}</span>
                    <NtiBar score={score} />
                    <StatusBadge
                      label={item.risk || "LOW"}
                      tone={item.risk === "CRITICAL" ? "danger" : item.risk === "HIGH" ? "warn" : "neutral"}
                    />
                  </Link>
                );
              })}
            </div>
          ) : (
            /* Card rows */
            <div className="space-y-3">
              {visible.map((item) => {
                const score = item.nti?.composite_score ?? item.nti?.confidence ?? item.confidence;
                return (
                  <Link
                    key={item.id}
                    href={`/narratives/${item.id}/investigate`}
                    className="flex items-center gap-4 rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4 transition hover:bg-shell-elevated/80"
                  >
                    <NtiScoreRing score={score} size="sm" />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-shell-ink">{item.title}</h3>
                        <StatusBadge label={item.risk || "LOW"} tone={item.risk === "CRITICAL" ? "danger" : item.risk === "HIGH" ? "warn" : "neutral"} />
                      </div>
                      <p className="mt-1.5 text-xs text-shell-ink line-clamp-2">{item.why_it_matters}</p>
                      <p className="mt-2 text-xs text-shell-ink">
                        Next: {String(item.recommended_next_action ?? "investigate")}
                      </p>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}

          {sorted.length > 10 && (
            <button
              type="button"
              onClick={() => setShowAll((v) => !v)}
              className="mt-3 w-full text-center text-[10px] text-shell-ink hover:text-shell-ink transition"
            >
              {showAll ? `Show fewer â†‘` : `Show all ${sorted.length} threats â†“`}
            </button>
          )}

          {visible.length === 0 && (
            <p className="text-sm text-shell-ink py-2">No threats match the current filter.</p>
          )}
        </SectionCard>

        <SectionCard title="Pending Approvals" kicker="Respond">
          <div className="space-y-3">
            {pending_approvals.length ? (
              pending_approvals.map((item) => (
                <Link
                  key={item.format_id}
                  href={`/narratives/${item.narrative_id}/respond`}
                  className="block rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4 text-sm text-shell-ink transition hover:bg-shell-elevated/80"
                >
                  <p className="font-semibold text-shell-ink">{item.narrative_title}</p>
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <span>{item.format_type} awaiting review</span>
                    <div className="flex items-center gap-2">
                      {item.approval_blocked ? (
                        <span className="rounded-full border border-nos-red/20 bg-nos-red/10 px-2 py-0.5 text-[10px] uppercase tracking-[0.14em] text-nos-red">
                          Blocked
                        </span>
                      ) : null}
                      {item.risk && (
                        <StatusBadge
                          label={item.risk}
                          tone={item.risk === "CRITICAL" ? "danger" : item.risk === "HIGH" ? "warn" : "neutral"}
                        />
                      )}
                    </div>
                  </div>
                </Link>
              ))
            ) : (
              <p className="text-sm text-shell-ink">No pending approvals right now.</p>
            )}
          </div>
        </SectionCard>
      </div>
    </div>
  );
}
