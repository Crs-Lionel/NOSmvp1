"use client";

import { use } from "react";
import Link from "next/link";
import { Button, Card, Callout, Tag } from "@blueprintjs/core";
import { workspaceClient } from "@/lib/clients";
import type { DeploymentActionRequest, DeploymentDetailPayload } from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { SectionCard } from "@/components/ui/section-card";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";

function statusTone(status: string): "success" | "danger" | "warn" | "neutral" {
  const s = status?.toUpperCase();
  if (s === "LIVE" || s === "DELIVERED" || s === "SUCCESS") return "success";
  if (s === "FAILED" || s === "ERROR") return "danger";
  if (s === "PENDING" || s === "QUEUED" || s === "SUSPENDED") return "warn";
  return "neutral";
}

export default function DeploymentDetailPage({ params }: { params: Promise<{ deploymentId: string }> }) {
  const { deploymentId } = use(params);

  const query = useClientQuery<DeploymentDetailPayload>(["ui", "deployment", deploymentId], () =>
    workspaceClient.getDeployment(deploymentId)
  );

  const suspendAction = useApiActionFn<unknown, DeploymentActionRequest>(
    (body) => workspaceClient.suspendDeployment(deploymentId, body),
    [["ui", "deployment", deploymentId]]
  );
  const rollbackAction = useApiActionFn<unknown, DeploymentActionRequest>(
    (body) => workspaceClient.rollbackDeployment(deploymentId, body),
    [["ui", "deployment", deploymentId]]
  );

  if (query.isLoading) return <LoadingState label="Loading deployment..." />;
  if (query.error || !query.data) return <ErrorState message={`Deployment ${deploymentId} not found.`} />;

  const d = query.data;
  const tone = statusTone(d.deployment_status ?? "");
  const isActive = d.deployment_status?.toUpperCase() === "LIVE";

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Action Trace"
        title={`Deployment #${d.id}`}
        description="Review rollout status, linked narrative context, and deployment control actions for this response."
        aside={<HeroChip label="Status" value={d.deployment_status || "UNKNOWN"} tone={tone} />}
      >
        <div className="flex flex-wrap gap-2">
          <HeroChip label="Channel" value={d.channel || "â€”"} />
          <HeroChip label="Narrative" value={String(d.narrative_id ?? "â€”")} />
          <HeroChip label="Response" value={String(d.response_id ?? "â€”")} />
          {d.created_at ? (
            <HeroChip
              label="Created"
              value={new Date(d.created_at).toLocaleDateString(undefined, {
                month: "short",
                day: "numeric",
                year: "numeric",
              })}
            />
          ) : null}
        </div>
      </PageHero>

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
        <SectionCard title="Linked Narrative" kicker="Context">
          <p className="text-sm text-shell-ink">{d.narrative_title}</p>
          <p className="mt-1 text-xs text-shell-muted">Narrative ID: {d.narrative_id}</p>
          {d.narrative_route ? (
            <div className="mt-4 flex flex-wrap gap-3">
              <Link href={d.narrative_route} className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2 text-sm text-shell-muted transition hover:bg-shell-elevated/80">
                View Outcomes
              </Link>
              <Link href={`/narratives/${d.narrative_id}/investigate`} className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2 text-sm text-shell-muted transition hover:bg-shell-elevated/80">
                Investigate
              </Link>
            </div>
          ) : null}
        </SectionCard>

        <SectionCard title="Deployment Controls" kicker="Actions">
          <div className="space-y-3">
            <Callout intent="primary" className="bp6-callout">
              Suspend pauses the deployment without removing it.
            </Callout>
            <Button
              fill
              intent="warning"
              large
              disabled={!isActive || suspendAction.isPending || suspendAction.isSuccess}
              onClick={() => suspendAction.mutate({})}
            >
              {suspendAction.isPending ? "Suspending..." : suspendAction.isSuccess ? "Suspended" : "Suspend Deployment"}
            </Button>
            {!isActive && !suspendAction.isSuccess ? (
              <p className="text-xs text-shell-muted/60">Only LIVE deployments can be suspended.</p>
            ) : null}

            <Callout intent="danger" className="bp6-callout">
              Rollback reverts the deployment and marks it inactive.
            </Callout>
            <Button
              fill
              intent="danger"
              large
              disabled={rollbackAction.isPending || rollbackAction.isSuccess}
              onClick={() => rollbackAction.mutate({})}
            >
              {rollbackAction.isPending ? "Rolling back..." : rollbackAction.isSuccess ? "Rolled back" : "Rollback"}
            </Button>

            {(suspendAction.error || rollbackAction.error) ? (
              <p className="text-xs text-nos-red">{(suspendAction.error || rollbackAction.error)?.message}</p>
            ) : null}
          </div>
        </SectionCard>
      </div>
    </div>
  );
}
