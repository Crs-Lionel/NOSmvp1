"use client";

import { use } from "react";
import Link from "next/link";
import { Button, Card, Tag } from "@blueprintjs/core";
import { workspaceClient } from "@/lib/clients";
import type { WorkspaceSnapshotPayload } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { SectionCard } from "@/components/ui/section-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { NarrativeGraph } from "@/components/ui/narrative-graph";
import { NarrativeTimeline } from "@/components/ui/narrative-timeline";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";

export default function WorkspaceSnapshotPage({ params }: { params: Promise<{ snapshotId: string }> }) {
  const { snapshotId } = use(params);

  const query = useClientQuery<WorkspaceSnapshotPayload>(["workspace", "snapshot", snapshotId], () =>
    workspaceClient.getWorkspaceSnapshot(snapshotId)
  );

  if (query.isLoading) return <LoadingState label="Loading workspace snapshot..." />;
  if (query.error || !query.data) {
    return (
      <Card className="bp6-card w-full max-w-sm border border-nos-red/20 bg-nos-red/10 p-6 text-sm text-nos-red">
        <p>Snapshot not found or access denied.</p>
          <p className="mt-2 text-xs text-nos-red/60">
          This snapshot may have been deleted, or you may need analyst access.
        </p>
        <Link
          href="/narratives"
          className="mt-4 inline-flex rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2 text-sm text-shell-muted transition hover:bg-shell-elevated/80"
        >
          Browse Narratives
        </Link>
      </Card>
    );
  }

  const snap = query.data;
  const narrative = snap.data?.narrative;
  const riskTone = narrative?.risk === "CRITICAL" ? "danger" : narrative?.risk === "HIGH" ? "warn" : "neutral";

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Investigation Snapshot Â· Read-only"
        title={snap.title ?? narrative?.title ?? `Snapshot #${snap.id}`}
        description={narrative?.description ?? "No description recorded in this snapshot."}
        aside={narrative?.nti ? <NtiScoreRing score={narrative.nti.composite_score ?? narrative.nti.confidence} size="lg" /> : undefined}
      >
        <div className="flex flex-wrap items-center gap-2">
          {narrative?.risk ? <HeroChip label="Risk" value={narrative.risk} tone={riskTone} /> : null}
          {snap.analyst_id ? <HeroChip label="Analyst" value={snap.analyst_id} /> : null}
          {snap.created_at ? (
            <HeroChip
              label="Captured"
              value={new Date(snap.created_at).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })}
            />
          ) : null}
          <HeroChip label="Posts" value={String(snap.data?.evidence_pack?.summary?.post_count ?? 0)} />
          <HeroChip label="Actors" value={String(snap.data?.actors?.length ?? 0)} />
          <HeroChip label="Graph Nodes" value={String(snap.data?.graph?.nodes?.length ?? 0)} />
          {narrative ? (
            <Link
              href={`/narratives/${narrative.id}/investigate`}
              className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-1.5 text-xs text-shell-muted transition hover:bg-shell-elevated/80"
            >
              Open Live Workspace
            </Link>
          ) : null}
        </div>
      </PageHero>

      {(snap.data?.evidence_pack?.evidence_samples ?? []).length > 0 ? (
        <SectionCard title="Evidence Samples" kicker="Frozen at snapshot time">
          <div className="space-y-2">
            {(snap.data?.evidence_pack?.evidence_samples ?? []).slice(0, 6).map((sample, i) => (
              <Card key={i} className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-3 text-xs text-shell-muted leading-relaxed">
                {sample}
              </Card>
            ))}
          </div>
        </SectionCard>
      ) : null}

      {snap.data?.graph && (snap.data.graph.nodes?.length ?? 0) > 0 ? (
        <SectionCard title="Entity Graph" kicker="Snapshot">
          <NarrativeGraph graph={snap.data.graph} />
        </SectionCard>
      ) : null}

      {(snap.data?.lifecycle ?? []).length > 0 ? (
        <SectionCard title="Lifecycle at Snapshot" kicker="Stage History">
          <NarrativeTimeline lifecycle={snap.data?.lifecycle ?? []} />
        </SectionCard>
      ) : null}

      {(snap.data?.actors ?? []).length > 0 ? (
        <SectionCard title="Key Actors" kicker="Registry">
          <div className="grid gap-2 md:grid-cols-2">
            {(snap.data?.actors ?? []).map((actor) => (
              <Card key={actor.id} className="bp6-card flex items-center justify-between border border-shell-border/40 bg-shell-panel/95 px-3 py-2">
                <span className="text-sm text-shell-ink">{actor.label}</span>
                {actor.risk ? (
                  <StatusBadge
                    label={actor.risk}
                    tone={actor.risk === "CRITICAL" ? "danger" : actor.risk === "HIGH" ? "warn" : "neutral"}
                  />
                ) : null}
              </Card>
            ))}
          </div>
        </SectionCard>
      ) : null}
    </div>
  );
}
