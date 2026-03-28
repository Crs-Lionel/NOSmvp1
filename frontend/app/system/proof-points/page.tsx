"use client";

import { workspaceClient } from "@/lib/clients";
import type { ProofPointsPayload } from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";
import { STALE } from "@/lib/query-client";

function confTone(label?: string): "success" | "warn" | "danger" | "neutral" {
  const l = label?.toUpperCase();
  if (l === "HIGH" || l === "STRONG") return "success";
  if (l === "MEDIUM" || l === "MODERATE") return "warn";
  if (l === "INSUFFICIENT" || l === "LOW") return "danger";
  return "neutral";
}

export default function ProofPointsPage() {
  const query = useClientQuery<ProofPointsPayload>(
    ["proof-points"],
    () => workspaceClient.getProofPoints(),
    { staleTime: STALE.slow }
  );

  if (query.isLoading) return <LoadingState label="Loading proof points..." />;
  if (query.error || !query.data) return <ErrorState message="Proof points unavailable." />;

  const { capability_proof: cap, measurement_proof: meas, claims_proof: claims } = query.data;
  const effPct = Math.round((meas.effectiveness_rate ?? 0) * 100);

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Evidence Posture"
        title="Proof Points"
        description="Validate platform capability, measurement coverage, and external claim readiness from one evidence board."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Sources Ready" value={String(cap.ready_sources ?? 0)} tone="success" />
            <HeroChip label="Claims Ready" value={String(claims.can_claim_now ?? 0)} />
            <HeroChip label="Effectiveness" value={`${effPct}%`} tone="warn" />
          </div>
        }
      />

      <div className="grid gap-4 md:grid-cols-4">
        <MetricCard label="Ready Sources" value={cap.ready_sources ?? 0} />
        <MetricCard label="Channels Ready" value={cap.deployment_channels_ready ?? 0} />
        <MetricCard label="Evaluated Deployments" value={meas.evaluated_deployments ?? 0} />
        <MetricCard label="Effectiveness" value={`${effPct}%`} />
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <SectionCard title="Capability Proof" kicker="Infrastructure">
          <div className="space-y-3">
            <ProofRow label="Supported sources" value={cap.supported_sources ?? 0} tone="success" />
            <ProofRow label="Experimental sources" value={cap.experimental_sources ?? 0} tone="warn" />
            <ProofRow
              label="Sources online now"
              value={cap.ready_sources ?? 0}
              tone={(cap.ready_sources ?? 0) > 0 ? "success" : "danger"}
            />
            <ProofRow
              label="Deployment channels ready"
              value={cap.deployment_channels_ready ?? 0}
              tone={(cap.deployment_channels_ready ?? 0) > 0 ? "success" : "danger"}
            />
          </div>
        </SectionCard>

        <SectionCard title="Measurement Proof" kicker="Outcomes">
          <div className="space-y-3">
            <ProofRow
              label="Deployments evaluated"
              value={meas.evaluated_deployments ?? 0}
              tone={(meas.evaluated_deployments ?? 0) > 0 ? "success" : "neutral"}
            />
            <ProofRow
              label="Effectiveness rate"
              value={`${effPct}%`}
              tone={effPct >= 60 ? "success" : effPct >= 30 ? "warn" : "neutral"}
            />
            <div className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5">
              <p className="text-xs text-shell-muted">Confidence level</p>
              <StatusBadge
                label={meas.confidence_label || "INSUFFICIENT"}
                tone={confTone(meas.confidence_label)}
              />
            </div>
            {meas.baseline_comparison && Object.keys(meas.baseline_comparison).length > 0 && (
              <div className="space-y-1 rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5">
                <p className="text-xs uppercase tracking-wide text-shell-muted">Baseline comparison</p>
                {Object.entries(meas.baseline_comparison).map(([k, v]) => (
                  <div key={k} className="flex items-center justify-between text-xs">
                    <span className="capitalize text-shell-muted">{k.replace(/_/g, " ")}</span>
                    <span className="font-semibold text-shell-ink">{String(v)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </SectionCard>

        <SectionCard title="Claims Registry" kicker="Validated">
          <div className="space-y-3">
            <ProofRow
              label="Can claim now"
              value={claims.can_claim_now ?? 0}
              tone={(claims.can_claim_now ?? 0) > 0 ? "success" : "neutral"}
            />
            <ProofRow label="Needs validation first" value={claims.needs_validation ?? 0} tone="warn" />
            <ProofRow
              label="Do not claim"
              value={claims.do_not_claim ?? 0}
              tone={(claims.do_not_claim ?? 0) > 0 ? "danger" : "neutral"}
            />
            <p className="text-xs leading-relaxed text-shell-muted/60">
              Claims are tracked in the claims registry and validated against actual evidence
              before any external communication.
            </p>
          </div>
        </SectionCard>
      </div>
    </div>
  );
}

function ProofRow({
  label,
  value,
  tone,
}: {
  label: string;
  value: string | number;
  tone: "success" | "warn" | "danger" | "neutral";
}) {
  const colors = {
    success: "text-nos-green",
    warn: "text-shell-ink",
    danger: "text-nos-red",
    neutral: "text-shell-ink",
  };

  return (
    <div className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2.5">
      <p className="text-xs text-shell-muted">{label}</p>
      <p className={`text-sm font-semibold tabular-nums ${colors[tone]}`}>{value}</p>
    </div>
  );
}

