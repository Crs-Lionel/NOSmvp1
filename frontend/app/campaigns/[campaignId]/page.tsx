"use client";

import { use, useState } from "react";
import Link from "next/link";
import { Button, Card, Tag } from "@blueprintjs/core";
import { workspaceClient } from "@/lib/clients";
import type { CampaignDetail, CampaignTimelinePayload } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { SectionCard } from "@/components/ui/section-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { NarrativeTimeline } from "@/components/ui/narrative-timeline";

function statusTone(status?: string): "danger" | "warn" | "neutral" {
  const s = status?.toUpperCase();
  if (s === "ACTIVE") return "danger";
  if (s === "EMERGING") return "warn";
  return "neutral";
}

function riskTone(tier?: string): "danger" | "warn" | "neutral" {
  if (tier === "CRITICAL") return "danger";
  if (tier === "HIGH") return "warn";
  return "neutral";
}

function Chip({ label }: { label: string }) {
  return (
    <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-xs capitalize text-shell-muted">
      {label}
    </Tag>
  );
}

function IntervalBar({ hours }: { hours: number[] }) {
  if (!hours.length) return null;
  const avg = hours.reduce((a, b) => a + b, 0) / hours.length;
  const maxValue = Math.max(...hours, 1);

  return (
    <div className="space-y-1">
      <p className="text-xs text-shell-muted">
        Avg recurrence interval:{" "}
        <span className="text-shell-ink">{avg < 24 ? `${avg.toFixed(1)}h` : `${(avg / 24).toFixed(1)}d`}</span>
      </p>
      <div className="flex gap-1">
        {hours.slice(0, 10).map((h, i) => {
          const pct = Math.min((h / maxValue) * 100, 100);
          return <div key={i} className="h-6 w-3 self-end rounded bg-shell-accent/30" style={{ height: `${Math.max(pct * 0.24, 8)}px` }} title={`${h.toFixed(1)}h`} />;
        })}
      </div>
    </div>
  );
}

export default function CampaignDetailPage({ params }: { params: Promise<{ campaignId: string }> }) {
  const { campaignId } = use(params);

  const query = useClientQuery<CampaignDetail>(["ui", "campaign", campaignId], () => workspaceClient.getCampaign(campaignId));

  if (query.isLoading) return <LoadingState label="Loading campaign..." />;
  if (query.error || !query.data) return <ErrorState message={`Campaign "${campaignId}" not found or unavailable.`} />;

  const { campaign, linked_narratives } = query.data;
  const actors: string[] = Array.isArray(campaign.top_actors) ? campaign.top_actors : [];
  const platforms: string[] = Array.isArray(campaign.platforms) ? campaign.platforms : [];
  const intervals: number[] = Array.isArray(campaign.run_intervals_hours) ? campaign.run_intervals_hours : [];

  const actorNarrativeCount: Record<string, number> = {};
  for (const n of linked_narratives) {
    for (const a of n.top_actors ?? []) actorNarrativeCount[a] = (actorNarrativeCount[a] ?? 0) + 1;
  }
  const sharedActors = Object.entries(actorNarrativeCount).filter(([, count]) => count >= 2).sort((a, b) => b[1] - a[1]);

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Campaign Attribution"
        title={campaign.title || `Campaign ${campaignId}`}
        description={campaign.attribution}
        aside={
          <div className="flex flex-wrap gap-2">
            {campaign.status ? <HeroChip label="Status" value={campaign.status} tone={statusTone(campaign.status)} /> : null}
            {campaign.risk_tier ? <HeroChip label="Risk" value={campaign.risk_tier} tone={riskTone(campaign.risk_tier)} /> : null}
          </div>
        }
      >
        <div className="flex flex-wrap gap-2">
          <HeroChip label="Narratives" value={String(campaign.narrative_count ?? 0)} />
          {campaign.risk_score != null ? <HeroChip label="Risk Score" value={campaign.risk_score.toFixed(2)} tone={riskTone(campaign.risk_tier)} /> : null}
          {campaign.first_seen ? (
            <HeroChip
              label="First seen"
              value={new Date(campaign.first_seen).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
            />
          ) : null}
          {campaign.last_seen ? (
            <HeroChip
              label="Last seen"
              value={new Date(campaign.last_seen).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
            />
          ) : null}
        </div>
      </PageHero>

      <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
        <div className="space-y-5">
          {actors.length > 0 ? (
            <SectionCard title="Top Actors" kicker={`${actors.length} attributed`}>
              <div className="flex flex-wrap gap-2">
                {actors.map((a) => <Chip key={a} label={a} />)}
              </div>
            </SectionCard>
          ) : null}

          {platforms.length > 0 ? (
            <SectionCard title="Active Platforms" kicker="Distribution">
              <div className="flex flex-wrap gap-2">
                {platforms.map((p) => <Chip key={p} label={p} />)}
              </div>
            </SectionCard>
          ) : null}

          {intervals.length > 0 ? (
            <SectionCard title="Recurrence Pattern" kicker="Timing">
              <IntervalBar hours={intervals} />
              {campaign.predicted_next_peak ? (
                <Card className="bp6-card mt-3 border border-shell-warning/20 bg-shell-warning/10 px-4 py-3">
                  <p className="text-xs uppercase tracking-[0.18em] text-shell-ink">Predicted Next Peak</p>
                  <p className="mt-1 text-sm text-shell-ink">
                    {new Date(campaign.predicted_next_peak).toLocaleString(undefined, {
                      month: "short",
                      day: "numeric",
                      year: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </p>
                </Card>
              ) : null}
            </SectionCard>
          ) : null}
        </div>

        <div className="space-y-5">
          <SectionCard title="Linked Narratives" kicker={linked_narratives.length ? `${linked_narratives.length} found` : "none"}>
            {linked_narratives.length === 0 ? (
              <div className="space-y-2">
                <p className="text-sm text-shell-muted">No narratives directly linked to this campaign ID yet.</p>
                <p className="text-xs text-shell-muted/60">Run campaign detection to associate narratives.</p>
              </div>
            ) : (
              <div className="space-y-2">
                {linked_narratives.map((n) => (
                  <Card key={n.id} className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-0">
                    <Link href={`/narratives/${n.id}/investigate`} className="flex items-center justify-between px-3 py-2.5 text-xs transition hover:bg-shell-elevated/80">
                      <span className="truncate font-medium text-shell-ink">{n.narrative_title || `Narrative ${n.id}`}</span>
                      {n.risk_level ? (
                        <StatusBadge
                          label={n.risk_level}
                          tone={n.risk_level === "CRITICAL" ? "danger" : n.risk_level === "HIGH" ? "warn" : "neutral"}
                        />
                      ) : null}
                    </Link>
                  </Card>
                ))}
              </div>
            )}
          </SectionCard>

          {campaign.actor_fingerprint ? (
            <SectionCard title="Actor Fingerprint" kicker="Signature">
              <p className="break-all font-mono text-xs text-shell-muted/60">{campaign.actor_fingerprint}</p>
            </SectionCard>
          ) : null}

          <SectionCard title="Campaign ID" kicker="Reference">
            <p className="break-all font-mono text-xs text-shell-muted/60">{campaignId}</p>
          </SectionCard>
        </div>
      </div>

      <CampaignTimelinePanel campaignId={campaignId} />

      {sharedActors.length > 0 ? (
        <SectionCard
          title="Cross-Narrative Actors"
          kicker={`${sharedActors.length} shared`}
          aside={<Tag minimal className="border border-nos-orange/30 px-2 py-0.5 text-[10px] text-nos-orange/80">Coordination signal</Tag>}
        >
          <p className="mb-3 text-xs text-shell-muted/70">
            Actors appearing in multiple narratives within this campaign. This is a strong coordination indicator.
          </p>
          <div className="space-y-1.5">
            {sharedActors.map(([actor, count]) => (
              <Card key={actor} className="bp6-card flex items-center justify-between border border-shell-border/60 bg-shell-panel/90 px-3 py-2">
                <span className="text-sm text-shell-ink">{actor}</span>
                <Tag minimal className="border border-nos-orange/30 bg-nos-orange/10 px-2 py-0.5 text-[10px] text-nos-orange">
                  {count} narratives
                </Tag>
              </Card>
            ))}
          </div>
        </SectionCard>
      ) : null}

      <div className="border-t border-shell-border/60 pt-4">
        <Link href="/campaigns" className="text-xs transition hover:text-shell-ink text-shell-muted">
          Back to Campaigns
        </Link>
      </div>
    </div>
  );
}

function CampaignTimelinePanel({ campaignId }: { campaignId: string }) {
  const [expanded, setExpanded] = useState(false);

  const query = useClientQuery<CampaignTimelinePayload>(
    ["ui", "campaign", campaignId, "timeline"],
    () => workspaceClient.getCampaignTimeline(campaignId),
    { enabled: expanded, staleTime: 5 * 60_000 }
  );

  const hasData = (query.data?.trajectory?.length ?? 0) > 0 || (query.data?.lifecycle?.length ?? 0) > 0;

  return (
    <Card className="bp6-card overflow-hidden border border-shell-border/60 bg-shell-panel/90 p-0">
      <button type="button" onClick={() => setExpanded((v) => !v)} className="flex w-full items-center justify-between px-5 py-4 text-left">
        <div>
          <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Campaign Timeline</p>
          <p className="mt-0.5 text-sm text-shell-ink">Activity and threat trajectory over time</p>
        </div>
        <span className="text-sm text-shell-muted">{expanded ? "Hide" : "Open"}</span>
      </button>

      {expanded ? (
        <div className="border-t border-shell-border/60 px-5 py-4">
          {query.isLoading ? <p className="animate-pulse text-xs text-shell-muted">Loading timeline...</p> : null}
          {query.error ? <p className="text-xs text-shell-muted/60">Timeline data unavailable for this campaign.</p> : null}
          {!query.isLoading && !query.error && !hasData ? (
            <p className="text-xs text-shell-muted/60">No trajectory data yet. Run the campaign analysis pipeline.</p>
          ) : null}
          {hasData ? <NarrativeTimeline trajectory={query.data?.trajectory ?? []} lifecycle={query.data?.lifecycle ?? []} /> : null}
        </div>
      ) : null}
    </Card>
  );
}

