"use client";

import Link from "next/link";
import { adminClient, workspaceClient } from "@/lib/clients";
import type { AdminSummaryPayload, EmptyActionRequest } from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import { MetricCard } from "@/components/ui/metric-card";
import { SectionCard } from "@/components/ui/section-card";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";

function AdminActionButton({
  label,
  pendingLabel,
  doneLabel,
  actionFn,
  invalidate,
  body,
  tone = "neutral",
}: {
  label: string;
  pendingLabel?: string;
  doneLabel?: string;
  actionFn: (body: EmptyActionRequest) => Promise<unknown>;
  invalidate?: unknown[][];
  body?: EmptyActionRequest;
  tone?: "neutral" | "warn" | "danger";
}) {
  const action = useApiActionFn<unknown, EmptyActionRequest>(actionFn, invalidate);
  const colorMap = {
    neutral: "border-shell-border/60 bg-shell-panel/90 text-shell-muted hover:bg-shell-elevated/80",
    warn: "border-shell-warning/30 bg-shell-warning/10 text-shell-warning hover:bg-shell-warning/20",
    danger: "border-nos-red/30 bg-nos-red/10 text-nos-red hover:bg-nos-red/20",
  };

  return (
    <div className="space-y-1">
      <button
        type="button"
        disabled={action.isPending || action.isSuccess}
        onClick={() => action.mutate(body ?? {})}
        className={`w-full rounded-xl border px-4 py-3 text-sm transition disabled:opacity-40 ${colorMap[tone]}`}
      >
        {action.isPending
          ? pendingLabel ?? `${label}...`
          : action.isSuccess
            ? doneLabel ?? "Done"
            : label}
      </button>
      {action.error && <p className="px-1 text-xs text-nos-red">{action.error.message}</p>}
    </div>
  );
}

export default function AdminPage() {
  const query = useClientQuery<AdminSummaryPayload>(["ui", "admin"], () =>
    adminClient.getAdminSummary()
  );

  if (query.isLoading) return <LoadingState label="Loading admin workspace..." />;
  if (query.error || !query.data) {
    return <ErrorState message="Admin workspace is unavailable or requires admin access." />;
  }

  const { tenant, role_modes, runtime } = query.data;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Operations Command"
        title="Admin Control Room"
        description="Govern tenant posture, replay critical workflows, and manage operator policy from one hardened control surface."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Tenant" value={tenant.tenant_id.slice(0, 8)} tone="success" />
            <HeroChip label="Mode" value={runtime.multi_tenant ? "federated" : "single-tenant"} />
            <HeroChip label="RBAC" value={`${role_modes.length} modes`} />
          </div>
        }
      />

      <div className="grid gap-4 md:grid-cols-4">
        <MetricCard label="Tenant" value={tenant.tenant_id.slice(0, 10)} detail={tenant.tenant_id} />
        <MetricCard label="Multi Tenant" value={runtime.multi_tenant ? "Enabled" : "Disabled"} />
        <MetricCard label="Database" value={runtime.database_backend} />
        <MetricCard label="Queue" value={runtime.queue_backend} />
      </div>

      <SectionCard title="Control Lanes" kicker="Navigate">
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
          {[
            { href: "/admin/fleet", label: "Fleet", detail: "Control plane and worker health" },
            { href: "/admin/audit", label: "Audit", detail: "Security and operator event trail" },
            { href: "/admin/nti-weights", label: "NTI", detail: "Threat model tuning and weights" },
            { href: "/admin/policy", label: "Policy", detail: "Version bundles and approval rules" },
            { href: "/admin/rbac", label: "RBAC", detail: "Role assignment and access posture" },
          ].map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 px-4 py-4 transition hover:bg-shell-elevated/80"
            >
              <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Lane</p>
              <p className="mt-2 text-sm font-semibold text-shell-ink">{item.label}</p>
              <p className="mt-1 text-xs leading-relaxed text-shell-muted">{item.detail}</p>
            </Link>
          ))}
        </div>
      </SectionCard>

      <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
        <SectionCard
          title="Admin Actions"
          kicker="Operations"
          aside={
            <div className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-3 py-1 text-[10px] uppercase tracking-[0.16em] text-shell-muted">
              Live Controls
            </div>
          }
        >
          <div className="space-y-3">
            <div>
              <p className="mb-2 text-xs uppercase tracking-[0.16em] text-shell-muted">Pipeline</p>
              <AdminActionButton
                label="Trigger Full Ingestion Pipeline"
                pendingLabel="Triggering..."
                doneLabel="Pipeline triggered"
                actionFn={workspaceClient.triggerPipeline}
                invalidate={[["ui", "system"], ["ui", "command"]]}
              />
            </div>

            <div>
              <p className="mb-2 text-xs uppercase tracking-[0.16em] text-shell-muted">Campaigns</p>
              <AdminActionButton
                label="Run Campaign Detection"
                pendingLabel="Detecting..."
                doneLabel="Detection complete"
                actionFn={workspaceClient.detectCampaigns}
                invalidate={[["ui", "campaigns"]]}
              />
            </div>

            <div>
              <p className="mb-2 text-xs uppercase tracking-[0.16em] text-shell-muted">NTI</p>
              <AdminActionButton
                label="Replay NTI Scores"
                pendingLabel="Replaying..."
                doneLabel="Replay complete"
                actionFn={adminClient.replayNtiScores}
                invalidate={[["ui", "command"]]}
              />
            </div>

            <div>
              <p className="mb-2 text-xs uppercase tracking-[0.16em] text-shell-muted">Queues</p>
              <AdminActionButton
                label="Clear All Queues"
                pendingLabel="Clearing..."
                doneLabel="Queues cleared"
                actionFn={adminClient.clearQueues}
                tone="warn"
              />
            </div>
          </div>
        </SectionCard>

        <SectionCard title="Role Modes" kicker="RBAC Doctrine">
          <div className="grid gap-3 md:grid-cols-2">
            {role_modes.map((mode) => (
              <div key={mode.id} className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4">
                <p className="text-[10px] uppercase tracking-[0.18em] text-shell-muted">Mode</p>
                <p className="mt-2 text-sm font-semibold text-shell-ink">{mode.label}</p>
                <p className="mt-1.5 text-xs leading-relaxed text-shell-muted">{mode.description}</p>
              </div>
            ))}
          </div>
        </SectionCard>
      </div>
    </div>
  );
}

