"use client";

import { use } from "react";
import Link from "next/link";
import { workspaceClient } from "@/lib/clients";
import type {
  ActorDetailPayload,
  ActorNetworkPayload,
  ActorTimelinePayload,
  FlagActorBotRequest,
} from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { SectionCard } from "@/components/ui/section-card";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { NarrativeTimeline } from "@/components/ui/narrative-timeline";

function riskLabel(score?: number): string {
  if (score == null) return "UNKNOWN";
  if (score >= 0.75) return "CRITICAL";
  if (score >= 0.5) return "HIGH";
  if (score >= 0.25) return "MEDIUM";
  return "LOW";
}

function riskTone(score?: number): "danger" | "warn" | "neutral" {
  if (score == null) return "neutral";
  if (score >= 0.75) return "danger";
  if (score >= 0.5) return "warn";
  return "neutral";
}

function BotProbabilityBar({ prob }: { prob: number }) {
  const pct = Math.round(prob * 100);
  const color = pct >= 70 ? "bg-nos-red" : pct >= 40 ? "bg-nos-orange" : "bg-nos-green";
  return (
    <div className="flex items-center gap-3">
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-shell-elevated/80">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span
        className={`text-xs font-semibold tabular-nums ${
          pct >= 70 ? "text-nos-red" : pct >= 40 ? "text-nos-orange" : "text-nos-green"
        }`}
      >
        {pct}%
      </span>
    </div>
  );
}

function fmt(iso: string) {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default function ActorDetailPage({
  params,
}: {
  params: Promise<{ actorId: string }>;
}) {
  const { actorId } = use(params);

  const actorQuery = useClientQuery<ActorDetailPayload>(["actor", actorId], () =>
    workspaceClient.getActor(actorId)
  );
  const networkQuery = useClientQuery<ActorNetworkPayload>(["actor", actorId, "network"], () =>
    workspaceClient.getActorNetwork(actorId)
  );
  const timelineQuery = useClientQuery<ActorTimelinePayload>(
    ["actor", actorId, "timeline"],
    () => workspaceClient.getActorTimeline(actorId),
    { staleTime: 5 * 60_000 }
  );

  const flagBotAction = useApiActionFn<unknown, FlagActorBotRequest>(
    (body) => workspaceClient.flagActorAsBot(actorId, body),
    [["actor", actorId]],
    { success: "Actor flagged as bot. Queue for review." }
  );

  if (actorQuery.isLoading) return <LoadingState label="Loading actor profile..." />;
  if (actorQuery.error || !actorQuery.data) {
    return <ErrorState message={`Actor "${actorId}" not found.`} />;
  }

  const actor = actorQuery.data;
  const network = networkQuery.data;
  const risk = riskLabel(actor.risk_score);
  const tone = riskTone(actor.risk_score);
  const platforms = actor.platforms ?? [];
  const skipKeys = new Set(["platforms", "accounts", "handles"]);
  const props: Array<[string, string]> = Object.entries({
    ...(actor.metadata || {}),
    ...(actor.properties || {}),
  })
    .filter(([k, v]) => !skipKeys.has(k) && v != null && v !== "")
    .map(([k, v]) => [k, String(v)]);

  const hasTimeline =
    (timelineQuery.data?.trajectory?.length ?? 0) > 0 ||
    (timelineQuery.data?.lifecycle?.length ?? 0) > 0;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Actor Profile"
        title={actor.label || actor.id}
        description="Review identity, network linkages, source footprint, and coordination signals for this tracked actor."
        aside={
          <div className="flex flex-wrap gap-2">
            {actor.is_bot && <HeroChip label="Status" value="Bot" tone="danger" />}
            <HeroChip label="Risk" value={risk} tone={tone} />
          </div>
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          <HeroChip label="Type" value={actor.actor_type || "UNKNOWN"} />
          <HeroChip label="Narratives" value={String(actor.narrative_count ?? "n/a")} />
          <HeroChip label="Sources" value={String(actor.source_count ?? "n/a")} />
          {actor.risk_score != null && (
            <HeroChip label="Score" value={actor.risk_score.toFixed(2)} tone={tone} />
          )}
          {actor.first_seen && <HeroChip label="First seen" value={fmt(actor.first_seen)} />}
          {actor.last_seen && <HeroChip label="Last seen" value={fmt(actor.last_seen)} />}
          {!actor.is_bot && (
            <button
              type="button"
              disabled={flagBotAction.isPending || flagBotAction.isSuccess}
              onClick={() => flagBotAction.mutate({ analyst_id: "analyst" })}
              className="rounded-xl border border-nos-red/30 bg-nos-red/5 px-3 py-1 text-xs text-nos-red transition-colors hover:bg-nos-red/15 disabled:opacity-40"
            >
              {flagBotAction.isPending ? "Flagging..." : flagBotAction.isSuccess ? "Flagged" : "Flag as Bot"}
            </button>
          )}
        </div>
        {flagBotAction.error && (
          <p className="mt-2 text-xs text-nos-red">{flagBotAction.error.message}</p>
        )}
      </PageHero>

      {actor.bot_probability != null && (
        <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 px-5 py-4">
          <p className="mb-2 text-xs uppercase tracking-[0.18em] text-shell-muted">Bot Probability</p>
          <BotProbabilityBar prob={actor.bot_probability} />
          <p className="mt-2 text-[10px] text-shell-muted/50">
            {actor.bot_probability >= 0.7
              ? "High likelihood of automated behavior. Review coordination patterns."
              : actor.bot_probability >= 0.4
                ? "Moderate automation signals detected."
                : "Low automation signal. Organic actor."}
          </p>
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
        <SectionCard title="Actor Network" kicker="Relationships">
          {networkQuery.isLoading && <p className="animate-pulse text-xs text-shell-muted">Loading network...</p>}
          {network ? (
            <div className="space-y-4">
              <div className="flex flex-wrap gap-3">
                <HeroChip label="Linked Nodes" value={String(network.nodes?.length ?? 0)} />
                <HeroChip label="Relationships" value={String(network.edges?.length ?? 0)} />
              </div>
              <div className="space-y-2">
                {(network.nodes || []).slice(0, 8).map((node) => (
                  <Link
                    key={node.id}
                    href={`/actors/${node.id}`}
                    className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs transition-colors hover:bg-shell-elevated/80"
                  >
                    <span className="text-shell-ink">{node.label || node.id}</span>
                    <span className="text-[10px] uppercase text-shell-accent/80">{node.type}</span>
                  </Link>
                ))}
              </div>
            </div>
          ) : (
            !networkQuery.isLoading && <p className="text-xs text-shell-muted/60">No network data available.</p>
          )}
        </SectionCard>

        <SectionCard title="Actor Properties" kicker="Intelligence">
          {props.length > 0 ? (
            <div className="space-y-2">
              {props.slice(0, 12).map(([key, value]) => (
                <div
                  key={key}
                  className="flex items-start justify-between gap-3 rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs"
                >
                  <span className="capitalize text-shell-muted">{key.replace(/_/g, " ")}</span>
                  <span className="max-w-[55%] break-words text-right text-shell-ink">{value}</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-shell-muted/60">No additional properties indexed.</p>
          )}
        </SectionCard>
      </div>

      {platforms.length > 0 && (
        <SectionCard title="Platform Accounts" kicker={`${platforms.length} known`}>
          <div className="grid gap-2 md:grid-cols-2">
            {platforms.map((p, i) => (
              <div
                key={`${p.platform}-${i}`}
                className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5"
              >
                <div>
                  <p className="text-xs font-medium capitalize text-shell-ink">{p.platform}</p>
                  {p.handle && <p className="mt-0.5 text-[10px] text-shell-muted/60">@{p.handle}</p>}
                </div>
                <div className="text-right">
                  {p.followers != null && (
                    <p className="text-xs text-shell-muted">{p.followers.toLocaleString()} followers</p>
                  )}
                  {p.url && (
                    <a
                      href={p.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-[10px] text-shell-accent/70 transition-colors hover:text-shell-accent"
                    >
                      View
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </SectionCard>
      )}

      {(hasTimeline || timelineQuery.isLoading) && (
        <SectionCard title="Activity Timeline" kicker="Threat History">
          {timelineQuery.isLoading ? (
            <p className="animate-pulse text-xs text-shell-muted">Loading timeline...</p>
          ) : (
            <NarrativeTimeline
              trajectory={timelineQuery.data?.trajectory ?? []}
              lifecycle={timelineQuery.data?.lifecycle ?? []}
            />
          )}
        </SectionCard>
      )}
    </div>
  );
}
