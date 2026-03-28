"use client";

import { briefClient, workspaceClient } from "@/lib/clients";
import type { BriefPayload, GenerateBriefRequest } from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import Link from "next/link";
import { Button, Card, Tag } from "@blueprintjs/core";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { SectionCard } from "@/components/ui/section-card";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { NtiSignalBreakdown } from "@/components/ui/signal-bar";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";

function GenerateBriefButton({ narrativeId, synthesised }: { narrativeId: string; synthesised?: boolean }) {
  const action = useApiActionFn<unknown, GenerateBriefRequest>(
    (body) => briefClient.generateNarrativeBrief(narrativeId, body),
    [["ui", "brief", narrativeId]],
    { success: "Brief generation queued. Refresh in a moment." }
  );

  return (
    <Button
      intent="primary"
      disabled={action.isPending || action.isSuccess}
      onClick={() => action.mutate({})}
    >
      {action.isPending ? "Generating..." : action.isSuccess ? "Queued" : synthesised ? "Regenerate Brief" : "Generate Full Brief"}
    </Button>
  );
}

export function BriefWorkspace({ narrativeId }: { narrativeId: string }) {
  const query = useClientQuery<BriefPayload>(["ui", "brief", narrativeId], () => workspaceClient.getBriefWorkspace(narrativeId));

  if (query.isLoading) return <LoadingState label="Loading analyst brief..." />;
  if (query.error || !query.data) return <ErrorState message="Brief unavailable for this narrative." />;

  const { narrative, brief, nti, version, generated_at } = query.data;
  const title = brief.narrative_title || narrative.title;
  const description = brief.narrative_description || narrative.description;
  const risk = brief.risk_level || narrative.risk || "LOW";
  const riskTone = risk === "CRITICAL" ? "danger" : risk === "HIGH" ? "warn" : "neutral";
  const keyFindings: string[] = Array.isArray(brief.key_findings) ? (brief.key_findings as string[]) : [];
  const actors: string[] = Array.isArray(brief.actors) ? (brief.actors as string[]) : [];
  const platforms: string[] = Array.isArray(brief.platforms) ? (brief.platforms as string[]) : [];

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <PageHero
        kicker="Analyst Brief"
        title={title}
        description={description}
        aside={nti.available ? <NtiScoreRing score={nti.nti_score} size="lg" /> : undefined}
      >
        <div className="flex flex-wrap items-center gap-2">
          <HeroChip label="Risk" value={risk} tone={riskTone} />
          {brief.synthesised ? <HeroChip label="Source" value="Auto-synthesised" /> : null}
          {version != null ? <HeroChip label="Version" value={`v${version}`} /> : null}
          {generated_at ? (
            <HeroChip
              label="Generated"
              value={new Date(generated_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
            />
          ) : null}
        </div>
      </PageHero>

      {brief.executive_summary ? (
        <SectionCard title="Executive Summary" kicker="LLM synthesis">
          <p className="text-sm leading-relaxed text-shell-ink">{brief.executive_summary as string}</p>
        </SectionCard>
      ) : null}

      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        <div className="space-y-5">
          {keyFindings.length > 0 ? (
            <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5">
              <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Key Findings</p>
              <ol className="mt-3 space-y-3">
                {keyFindings.map((finding, i) => (
                  <li key={`finding-${i}`} className="flex gap-3 text-sm">
                    <Tag minimal className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-shell-border/60 bg-shell-panel/90 p-0 text-[10px] font-bold text-shell-muted">
                      {i + 1}
                    </Tag>
                    <span className="text-shell-muted leading-relaxed">{finding}</span>
                  </li>
                ))}
              </ol>
            </Card>
          ) : null}

          {brief.recommended_action ? (
            <Card className="bp6-card border border-nos-green/20 bg-nos-green/5 p-5">
              <p className="text-xs uppercase tracking-[0.18em] text-nos-green">Recommended Action</p>
              <p className="mt-2 text-sm text-shell-ink">{brief.recommended_action as string}</p>
            </Card>
          ) : null}

          {brief.confidence_assessment ? (
            <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5">
              <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Confidence Assessment</p>
              <p className="mt-2 text-sm text-shell-muted">{brief.confidence_assessment as string}</p>
            </Card>
          ) : null}
        </div>

        <div className="space-y-5">
          {nti.available && nti.drivers.length > 0 ? (
            <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5">
              <NtiSignalBreakdown drivers={nti.drivers} missingSignals={nti.missing_signals} tier={nti.tier} />
            </Card>
          ) : null}

          {actors.length > 0 ? (
            <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5">
              <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Attributed Actors</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {actors.map((a) => (
                  <Tag key={a} minimal className="border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-xs text-shell-muted">
                    {a}
                  </Tag>
                ))}
              </div>
            </Card>
          ) : null}

          {platforms.length > 0 ? (
            <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5">
              <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Active Platforms</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {platforms.map((p) => (
                  <Tag key={p} minimal className="border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-xs capitalize text-shell-muted">
                    {p}
                  </Tag>
                ))}
              </div>
            </Card>
          ) : null}
        </div>
      </div>

      <div className="flex flex-wrap gap-3 border-t border-shell-border/60 pt-5">
        <GenerateBriefButton narrativeId={narrativeId} synthesised={brief.synthesised} />
        <Button onClick={() => window.print()}>Print / Export PDF</Button>
        <Link
          href={`/narratives/${narrativeId}/investigate`}
          className="rounded-lg border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5 text-sm text-shell-muted transition hover:bg-shell-elevated/80"
        >
          Back to Investigation
        </Link>
      </div>
    </div>
  );
}
