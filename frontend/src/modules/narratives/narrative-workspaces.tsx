"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { workspaceClient } from "@/lib/clients";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { MetricCard } from "@/components/ui/metric-card";
import { SectionCard } from "@/components/ui/section-card";
import { LoadingState } from "@/components/ui/loading-state";
import { WorkspaceSkeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/ui/error-state";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { NarrativeGraph } from "@/components/ui/narrative-graph";
import { NarrativeMap } from "@/components/ui/narrative-map";
import { useWorkspaceStore } from "@/store/workspace-store";
import { NarrativeTimeline } from "@/components/ui/narrative-timeline";
import { useToastStore } from "@/store/toast-store";
import type {
  InvestigationSnapshotRequest,
  LineagePayload,
  LifecycleEvent,
  NarrativeAnnotationRequest,
  NarrativeWorkspacePayload,
} from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";

export function NarrativeInvestigationWorkspace({ narrativeId }: { narrativeId: string }) {
  return <NarrativeWorkspacePage narrativeId={narrativeId} path="investigation" mode="Investigate" />;
}

export function NarrativeRespondWorkspace({ narrativeId }: { narrativeId: string }) {
  return <NarrativeWorkspacePage narrativeId={narrativeId} path="respond" mode="Respond" />;
}

export function NarrativeMeasureWorkspace({ narrativeId }: { narrativeId: string }) {
  return <NarrativeWorkspacePage narrativeId={narrativeId} path="outcomes" mode="Measure" />;
}

function NarrativeWorkspacePage({
  narrativeId,
  path,
  mode
}: {
  narrativeId: string;
  path: "investigation" | "respond" | "outcomes";
  mode: string;
}) {
  const query = useClientQuery<NarrativeWorkspacePayload>(
    ["ui", "narrative", narrativeId, path],
    () => workspaceClient.getNarrativeWorkspace(narrativeId, path)
  );
  const setSelectedNarrativeId = useWorkspaceStore((state) => state.setSelectedNarrativeId);

  useEffect(() => {
    setSelectedNarrativeId(Number(narrativeId));
    return () => setSelectedNarrativeId(null);
  }, [narrativeId, setSelectedNarrativeId]);

  if (query.isLoading) return <WorkspaceSkeleton />;
  if (query.error || !query.data) return <ErrorState message={`${mode} workspace is unavailable.`} />;

  const data = query.data;
  const summary = data.evidence_pack?.summary || {};
  const effectiveness = data.portfolio_effectiveness || {};

  return (
    <div className="space-y-5">
      <PageHero
        kicker={`${mode} Deck`}
        title={data.narrative.title}
        description={
          mode === "Investigate"
            ? "Trace evidence, validate provenance, and build the analyst case file."
            : mode === "Respond"
              ? "Move from research pack to governed response execution."
              : "Track deployments, performance, and learning signals."
        }
        aside={
          <NtiScoreRing
            score={data.narrative.nti?.composite_score ?? data.narrative.nti?.confidence ?? data.trust?.confidence}
            size="lg"
          />
        }
      >
        <div className="flex flex-wrap items-center gap-2">
          <HeroChip
            label="Risk"
            value={data.narrative.risk || "LOW"}
            tone={data.narrative.risk === "CRITICAL" ? "danger" : data.narrative.risk === "HIGH" ? "warn" : "neutral"}
          />
          <HeroChip label="Confidence" value={String(data.trust?.confidence ?? "n/a")} />
          <HeroChip label="Evidence" value={String(summary.post_count ?? data.deployments?.length ?? 0)} />
          {data.narrative.velocity != null && <HeroChip label="Velocity" value={String(data.narrative.velocity)} />}
          {data.narrative.freshness && <HeroChip label="Freshness" value={data.narrative.freshness} />}
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <WorkspacePill href={`/narratives/${narrativeId}/investigate`} active={path === "investigation"} label="Investigate" />
          <WorkspacePill href={`/narratives/${narrativeId}/respond`} active={path === "respond"} label="Respond" />
          <WorkspacePill href={`/narratives/${narrativeId}/measure`} active={path === "outcomes"} label="Measure" />
          <ShareButton narrativeId={narrativeId} mode={mode} />
        </div>
      </PageHero>

      {path === "investigation" ? (
        <div className="space-y-5">
          <div className="grid gap-3 md:grid-cols-4">
            <DeckFact label="Posts" value={String(summary.post_count ?? 0)} />
            <DeckFact label="Entities" value={String(data.graph?.summary?.nodes ?? 0)} />
            <DeckFact label="Edges" value={String(data.graph?.summary?.edges ?? 0)} />
            <DeckFact label="Snapshots" value={String(data.case_history?.snapshots?.length ?? 0)} />
          </div>

          {/* Evidence + Graph row */}
          <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
            <SectionCard
              title="Evidence Pack"
              kicker="Case File"
              aside={
                data.narrative.freshness ? (
                  <span className="rounded-full border border-nos-green/30 bg-nos-green/10 px-2.5 py-0.5 text-[10px] text-nos-green">
                    Fresh Â· {data.narrative.freshness}
                  </span>
                ) : (
                  <span className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-2.5 py-0.5 text-[10px] text-shell-muted/50">
                    Age unknown
                  </span>
                )
              }
            >
              <div className="mb-4 grid gap-2 sm:grid-cols-3">
                <DeckFact label="Evidence Posts" value={String(summary.post_count ?? 0)} />
                <DeckFact label="Case Notes" value={String(data.case_history?.annotations?.length ?? 0)} />
                <DeckFact label="Graph Links" value={String(data.graph?.summary?.edges ?? 0)} />
              </div>
              <div className="space-y-3 text-sm text-shell-muted">
                {(data.evidence_pack?.evidence_samples || []).slice(0, 6).length > 0 ? (
                  (data.evidence_pack?.evidence_samples || []).slice(0, 6).map((sample, index) => (
                    <div
                      key={`${sample}-${index}`}
                      className="group relative rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3 text-xs leading-relaxed"
                    >
                      {sample}
                      <button
                        type="button"
                        title="Copy to clipboard"
                        onClick={() => navigator.clipboard.writeText(sample)}
                        className="absolute right-2 top-2 opacity-0 group-hover:opacity-100 rounded-lg border border-shell-border/60 bg-shell-panel/90 px-1.5 py-0.5 text-[10px] text-shell-muted/60 transition-opacity hover:bg-shell-elevated/80"
                      >
                        Copy
                      </button>
                    </div>
                  ))
                ) : (
                  <p className="text-xs text-shell-muted/60">No evidence samples indexed yet.</p>
                )}
              </div>
            </SectionCard>

            <div className="space-y-5">
              {/* NTI score detail */}
              <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90 p-4">
                <div className="flex items-center justify-between gap-3">
                  <div>
                    <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">NTI Score</p>
                    <p className="mt-1 text-[11px] text-shell-muted/65">Composite threat index for the active case.</p>
                  </div>
                  <span className="rounded-full border border-shell-border/60 bg-shell-elevated/60 px-2 py-0.5 text-[10px] uppercase tracking-[0.14em] text-shell-muted/70">
                    Live signal
                  </span>
                </div>
                <div className="mt-3 flex items-center gap-4">
                  <NtiScoreRing
                    score={data.narrative.nti?.composite_score ?? data.narrative.nti?.confidence ?? data.trust?.confidence}
                    size="lg"
                  />
                  <div className="text-sm text-shell-muted space-y-1">
                    <p>Narrative Threat Index composite score</p>
                    <p className="text-xs">6-signal weighted algorithm (0â€“100)</p>
                    <p className="text-xs text-shell-accent">Higher = more threatening</p>
                  </div>
                </div>
              </div>

              {/* Graph */}
              {data.graph && (
                <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90 p-4">
                  <p className="mb-2 text-xs uppercase tracking-[0.18em] text-shell-muted">
                    Entity Graph â€” {data.graph.summary?.nodes ?? 0} nodes, {data.graph.summary?.edges ?? 0} edges
                  </p>
                  <NarrativeGraph graph={data.graph} />
                </div>
              )}

              {/* Geospatial map */}
              {data.map && <NarrativeMap mapData={data.map} />}
            </div>
          </div>

          {/* NTI Trajectory Timeline */}
          <SectionCard title="NTI Trajectory" kicker="Timeline">
            <NarrativeTimeline
              lifecycle={Array.isArray(data.lifecycle) ? data.lifecycle : []}
              deployments={data.deployments ?? []}
            />
          </SectionCard>

          {/* Lifecycle timeline + case notes row */}
          <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
            <SectionCard title="Narrative Lifecycle" kicker="Stage History">
              <LifecycleTimeline events={Array.isArray(data.lifecycle) ? data.lifecycle : []} />
            </SectionCard>
            <CaseNotesPanel narrativeId={narrativeId} annotations={data.case_history?.annotations || []} />
          </div>

          {/* Brief + respond links */}
          <div className="flex flex-wrap gap-3">
            <Link
              href={`/briefs/${narrativeId}`}
              className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2.5 text-sm text-shell-muted transition hover:bg-shell-elevated/80"
            >
              View Analyst Brief â†’
            </Link>
            <Link
              href={`/narratives/${narrativeId}/respond`}
              className="rounded-xl border border-shell-accent/30 bg-shell-accent/10 px-4 py-2.5 text-sm text-shell-accent transition hover:bg-shell-accent/20"
            >
              Move to Respond â†’
            </Link>
          </div>

          <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
            <LineagePanel narrativeId={narrativeId} />
            <SnapshotPanel narrativeId={narrativeId} snapshots={data.case_history?.snapshots ?? []} />
          </div>
        </div>
      ) : null}

      {path === "respond" ? (
        <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
          <SectionCard title="Research Pack" kicker="Response Foundation">
            <p className="text-sm text-shell-muted">
              Strategy: <span className="text-shell-ink">{data.research_pack?.response_strategy?.strategy_id || "rebuttal"}</span>
            </p>
            <p className="mt-3 text-sm text-shell-muted">{data.research_pack?.response_strategy?.why_this_strategy}</p>
            <div className="mt-4 space-y-2 text-sm text-shell-muted">
              {(data.research_pack?.operator_guidance || []).slice(0, 5).map((entry, index) => (
                <div key={`${entry}-${index}`} className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3">{entry}</div>
              ))}
            </div>
          </SectionCard>
          <SectionCard title="Run and Approval State" kicker="Governed Execution">
            <div className="space-y-4">
              <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4">
                <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Response Runs</p>
                <div className="mt-3 space-y-2 text-sm text-shell-muted">
                  {(data.response_runs || []).slice(0, 4).map((run) => (
                    <p key={run.id}>Run {run.id}: {run.current_stage} ({run.run_status})</p>
                  ))}
                </div>
              </div>
              <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4">
                <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Approval Queue</p>
                <div className="mt-3 space-y-2 text-sm text-shell-muted">
                  {(data.approval_queue || []).slice(0, 4).map((item) => (
                    <p key={item.format_id}>{item.format_type} waiting on review</p>
                  ))}
                </div>
              </div>
            </div>
          </SectionCard>
        </div>
      ) : null}

      {path === "outcomes" ? (
        <div className="grid gap-5 xl:grid-cols-[1.05fr_0.95fr]">
          <SectionCard title="Outcome Summary" kicker="Measure">
            <div className="grid gap-4 md:grid-cols-3">
              <MetricCard label="Evaluated" value={effectiveness.total_evaluated ?? 0} />
              <MetricCard label="Effectiveness Rate" value={`${Math.round(Number(effectiveness.effectiveness_rate || 0) * 100)}%`} />
              <MetricCard label="Velocity Delta" value={String(effectiveness.avg_velocity_delta ?? 0)} />
            </div>
            <div className="mt-4 rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4 text-sm text-shell-muted">
              {(data.recommendations || []).slice(0, 4).map((entry, index) => (
                <p key={`${entry}-${index}`} className={index > 0 ? "mt-2" : ""}>{entry}</p>
              ))}
            </div>
          </SectionCard>
          <SectionCard title="Deployments" kicker="Action Trace">
            <div className="space-y-3 text-sm text-shell-muted">
              {(data.deployments || []).slice(0, 6).map((deployment) => (
                <div key={deployment.id} className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3">
                  <p className="font-semibold text-shell-ink">{deployment.channel}</p>
                  <p className="mt-1">{deployment.deployment_status}</p>
                  <p className="mt-1 text-xs">{deployment.created_at}</p>
                </div>
              ))}
            </div>
          </SectionCard>
        </div>
      ) : null}
    </div>
  );
}

function CaseNotesPanel({
  narrativeId,
  annotations,
}: {
  narrativeId: string;
  annotations: Array<{ id: number; note: string }>;
}) {
  const [note, setNote] = useState("");
  const addNote = useApiActionFn<unknown, NarrativeAnnotationRequest>(
    (body) => workspaceClient.createNarrativeAnnotation(narrativeId, body),
    [["ui", "narrative", narrativeId, "investigation"]],
    { success: "Case note saved." }
  );

  const handleSubmit = () => {
    if (!note.trim()) return;
    addNote.mutate({ analyst_id: "analyst", note: note.trim() });
    setNote("");
  };

  return (
    <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90 p-4 flex flex-col gap-4">
      <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Case Notes</p>

      <div className="flex-1 space-y-2 overflow-y-auto max-h-48">
        {annotations.length === 0 && (
          <p className="text-xs text-shell-muted/60">No case notes yet.</p>
        )}
        {annotations.map((ann) => (
          <div key={ann.id} className="rounded-xl border border-shell-border/60 bg-shell-panel/90 p-2.5 text-xs text-shell-muted">
            {ann.note}
          </div>
        ))}
        {addNote.isSuccess && (
          <div className="rounded-xl border border-nos-green/20 bg-nos-green/5 p-2.5 text-xs text-nos-green">
            Note saved. Reload to refresh the list.
          </div>
        )}
      </div>

      <div className="space-y-2">
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Add a case noteâ€¦"
          rows={2}
          className="w-full rounded-xl border border-shell-border/60 bg-shell-bg px-3 py-2 text-xs text-shell-ink outline-none placeholder:text-shell-muted resize-none focus:border-shell-accent/40"
        />
        <button
          type="button"
          disabled={!note.trim() || addNote.isPending}
          onClick={handleSubmit}
          className="w-full rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs text-shell-muted transition hover:bg-shell-elevated/80 disabled:opacity-40"
        >
          {addNote.isPending ? "Savingâ€¦" : "Save Note"}
        </button>
        {addNote.error && (
          <p className="text-xs text-nos-red">{addNote.error.message}</p>
        )}
      </div>
    </div>
  );
}

function exportLineageJSON(edges: LineagePayload["data"] extends infer T ? T extends Array<infer U> ? U[] : never : never, narrativeId: string) {
  const blob = new Blob([JSON.stringify(edges, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `lineage-narrative-${narrativeId}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

function LineagePanel({ narrativeId }: { narrativeId: string }) {
  const [expanded, setExpanded] = useState(false);
  const [groupBy, setGroupBy] = useState(false);

  const query = useClientQuery<LineagePayload>(
    ["lineage", "narrative", narrativeId],
    () => workspaceClient.getNarrativeLineage(narrativeId),
    { enabled: expanded, staleTime: 5 * 60_000 }
  );

  const edges = query.data?.data ?? query.data?.items ?? [];

  // Group edges by source_type for tree view
  const grouped: Record<string, typeof edges> = {};
  if (groupBy) {
    for (const e of edges) {
      const key = e.source_type ?? "unknown";
      (grouped[key] = grouped[key] ?? []).push(e);
    }
  }

  // Freshness of oldest edge
  const oldestEdge = edges.reduce<typeof edges[number] | null>((oldest, e) => {
    if (!e.created_at) return oldest;
    if (!oldest?.created_at) return e;
    return e.created_at < oldest.created_at ? e : oldest;
  }, null);
  const ageMs = oldestEdge?.created_at
    ? Date.now() - new Date(oldestEdge.created_at).getTime()
    : null;
  const ageLabel = ageMs == null
    ? null
    : ageMs < 3_600_000
      ? "< 1h ago"
      : ageMs < 86_400_000
        ? `${Math.floor(ageMs / 3_600_000)}h ago`
        : `${Math.floor(ageMs / 86_400_000)}d ago`;

  return (
    <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between px-5 py-4 text-left"
      >
        <div>
          <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Data Lineage</p>
          <p className="mt-0.5 text-sm text-shell-ink">Provenance trace for this narrative</p>
        </div>
        <div className="flex items-center gap-3">
          {ageLabel && expanded && (
            <span className="text-[10px] text-shell-muted/50">oldest: {ageLabel}</span>
          )}
          <span className="text-shell-muted text-sm">{expanded ? "â–²" : "â–¼"}</span>
        </div>
      </button>

      {expanded && (
        <div className="border-t border-shell-border/60 px-5 py-4 space-y-3">
          {query.isLoading && (
            <p className="text-xs text-shell-muted animate-pulse">Loading lineageâ€¦</p>
          )}
          {query.error && (
            <p className="text-xs text-nos-red">
              Lineage unavailable â€” admin access required or no edges recorded.
            </p>
          )}
          {!query.isLoading && !query.error && edges.length === 0 && (
            <p className="text-xs text-shell-muted/60">
              No lineage edges recorded for this narrative. Run the ingestion pipeline to generate provenance.
            </p>
          )}
          {edges.length > 0 && (
            <>
              {/* Controls */}
              <div className="flex items-center gap-2 justify-between">
                <span className="text-[10px] text-shell-muted/50">{edges.length} edges</span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setGroupBy((v) => !v)}
                    className={`rounded-lg border px-2 py-0.5 text-[10px] transition-all ${
                      groupBy
                        ? "border-shell-border/80 bg-shell-elevated/80 text-shell-ink"
                        : "border-shell-border/40 text-shell-muted/50 hover:text-shell-muted"
                    }`}
                  >
                    Group by source
                  </button>
                  <button
                    type="button"
                    onClick={() => exportLineageJSON(edges, narrativeId)}
                    className="rounded-lg border border-shell-border/40 px-2 py-0.5 text-[10px] text-shell-muted/50 hover:text-shell-muted hover:border-shell-border/80 transition-all"
                  >
                    Export JSON â†“
                  </button>
                </div>
              </div>

              {groupBy ? (
                <div className="space-y-4">
                  {Object.entries(grouped).map(([srcType, grpEdges]) => (
                    <div key={srcType}>
                      <p className="text-[10px] uppercase tracking-[0.14em] text-shell-muted/60 mb-1.5">
                        {srcType} ({grpEdges.length})
                      </p>
                      <div className="space-y-1.5">
                        {grpEdges.slice(0, 8).map((edge, i) => (
                          <LineageEdgeRow key={edge.edge_id ?? i} edge={edge} />
                        ))}
                        {grpEdges.length > 8 && (
                          <p className="text-[10px] text-shell-muted/40 pl-2">+{grpEdges.length - 8} more</p>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="space-y-1.5">
                  {edges.slice(0, 15).map((edge, i) => (
                    <LineageEdgeRow key={edge.edge_id ?? i} edge={edge} />
                  ))}
                  {edges.length > 15 && (
                    <p className="text-xs text-shell-muted/60">+{edges.length - 15} more edges</p>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function LineageEdgeRow({ edge }: { edge: NonNullable<LineagePayload["data"]>[number] }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs">
      <span className="rounded border border-shell-border/60 bg-shell-panel/90 px-1.5 py-0.5 uppercase text-[10px] text-shell-muted shrink-0">
        {edge.source_type ?? "?"}
      </span>
      <span className="font-mono text-shell-muted/60 truncate max-w-[72px]" title={edge.source_id}>
        {edge.source_id}
      </span>
      <span className="text-shell-muted/30 shrink-0">â”€â”€</span>
      <span className="text-shell-accent/80 shrink-0 text-[10px]">{edge.relationship}</span>
      <span className="text-shell-muted/30 shrink-0">â”€â”€â–¶</span>
      <span className="rounded border border-shell-border/60 bg-shell-panel/90 px-1.5 py-0.5 uppercase text-[10px] text-shell-muted shrink-0">
        {edge.target_type ?? "?"}
      </span>
      {edge.created_at && (
        <span className="ml-auto text-[10px] text-shell-muted/40 shrink-0">
          {new Date(edge.created_at).toLocaleDateString(undefined, {
            month: "short",
            day: "numeric",
          })}
        </span>
      )}
    </div>
  );
}

function SnapshotPanel({
  narrativeId,
  snapshots,
}: {
  narrativeId: string;
  snapshots: Array<{ id: number; title: string }>;
}) {
  const [expanded, setExpanded] = useState(false);
  const [title, setTitle] = useState("");
  const createSnapshot = useApiActionFn<unknown, InvestigationSnapshotRequest>(
    (body) => workspaceClient.createInvestigationSnapshot(narrativeId, body),
    [["ui", "narrative", narrativeId, "investigation"]],
    { success: "Snapshot saved." }
  );

  return (
    <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between px-5 py-4 text-left"
      >
        <div>
          <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Investigation Snapshots</p>
          <p className="mt-0.5 text-sm text-shell-ink">
            {snapshots.length} saved Â· shareable case file links
          </p>
        </div>
        <span className="text-shell-muted text-sm">{expanded ? "â–²" : "â–¼"}</span>
      </button>

      {expanded && (
        <div className="border-t border-shell-border/60 px-5 py-4 space-y-4">
          {/* Saved snapshots list */}
          {snapshots.length > 0 ? (
            <div className="space-y-2">
              {snapshots.map((snap) => (
                <div
                  key={snap.id}
                  className="flex items-center justify-between rounded-xl border border-shell-border/40 bg-shell-panel/95 px-3 py-2"
                >
                  <span className="text-xs text-shell-ink">{snap.title}</span>
                  <a
                    href={`/workspace/${snap.id}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-[10px] text-shell-muted/60 hover:text-shell-muted transition-colors"
                  >
                    Open â†—
                  </a>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-shell-muted/60">No snapshots yet.</p>
          )}

          {/* Create new snapshot */}
          <div className="space-y-2 pt-2 border-t border-shell-border/60">
            <p className="text-xs text-shell-muted/60">Create new snapshot</p>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Snapshot titleâ€¦"
              className="w-full rounded-xl border border-shell-border/60 bg-shell-bg px-3 py-2 text-xs text-shell-ink outline-none placeholder:text-shell-muted/40 focus:border-shell-accent/30"
            />
            <button
              type="button"
              disabled={!title.trim() || createSnapshot.isPending}
              onClick={() => {
                createSnapshot.mutate({ title: title.trim(), analyst_id: "analyst" });
                setTitle("");
              }}
              className="w-full rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs text-shell-muted hover:bg-shell-elevated/80 disabled:opacity-40 transition-colors"
            >
              {createSnapshot.isPending ? "Savingâ€¦" : "Save Snapshot"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function ShareButton({ narrativeId, mode }: { narrativeId: string; mode: string }) {
  const push = useToastStore((s) => s.push);

  function handleShare() {
    const url = `${window.location.origin}/narratives/${narrativeId}/${mode.toLowerCase()}`;
    navigator.clipboard.writeText(url).then(() => {
      push("Workspace link copied to clipboard.", "success");
    }).catch(() => {
      push("Could not copy â€” use the address bar.", "warn");
    });
  }

  return (
    <button
      type="button"
      onClick={handleShare}
      className="rounded-full border border-shell-border/60 px-3 py-1.5 text-sm text-shell-muted hover:bg-shell-elevated/80 transition-colors"
      title="Copy shareable link to this workspace"
    >
      Share â†—
    </button>
  );
}

function WorkspacePill({
  href,
  active,
  label,
}: {
  href: string;
  active: boolean;
  label: string;
}) {
  return (
    <Link
      href={href}
      className={
        active
          ? "rounded-full border border-shell-accent/30 bg-shell-accent/15 px-3 py-1.5 text-sm font-medium text-shell-accent"
          : "rounded-full border border-shell-border/60 px-3 py-1.5 text-sm text-shell-muted hover:bg-shell-elevated/80"
      }
    >
      {label}
    </Link>
  );
}

function DeckFact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-shell-border/40 bg-shell-elevated/60 px-3 py-3">
      <p className="text-[10px] uppercase tracking-[0.16em] text-shell-muted/55">{label}</p>
      <p className="mt-1 text-lg font-semibold text-shell-ink">{value}</p>
    </div>
  );
}

const STAGE_COLORS: Record<string, string> = {
  EMERGING: "border-shell-warning/60 text-shell-warning",
  PEAK: "border-shell-warning/70 text-shell-warning",
  DECLINING: "border-shell-accent/60 text-shell-accent",
  DORMANT: "border-shell-muted/60 text-shell-muted",
  ACTIVE: "border-shell-success/60 text-shell-success",
  RESOLVED: "border-shell-success/60 text-shell-success",
};

function LifecycleTimeline({ events }: { events: LifecycleEvent[] }) {
  if (!events.length) {
    return (
      <p className="text-xs text-shell-muted/60">No lifecycle history recorded yet.</p>
    );
  }

  return (
    <ol className="relative border-l border-shell-border/60 pl-5 space-y-4">
      {events.slice(0, 12).map((event, index) => {
        const stage = (event.lifecycle_stage || event.stage || event.status || "UNKNOWN").toUpperCase();
        const stageColor = STAGE_COLORS[stage] || "border-shell-border/80 text-shell-muted";
        const timestamp = event.created_at || event.timestamp;

        return (
          <li key={event.id ?? index} className="relative">
            <span
              className={`absolute -left-[22px] flex h-4 w-4 items-center justify-center rounded-full border-2 bg-shell-bg ${stageColor}`}
            />
            <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-wide font-semibold ${stageColor}`}
                >
                  {stage}
                </span>
                {timestamp && (
                  <span className="text-[10px] text-shell-muted">
                    {new Date(timestamp).toLocaleString(undefined, {
                      month: "short",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                )}
              </div>
              {event.transition_reason && (
                <p className="mt-1.5 text-xs text-shell-muted">{event.transition_reason}</p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

