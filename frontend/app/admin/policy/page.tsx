"use client";

import { useState } from "react";
import { Button, Card, Callout, Tab, Tabs, Tag } from "@blueprintjs/core";
import { policyClient } from "@/lib/clients";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import type {
  PolicyActivePayload,
  PolicyDriftEntry,
  PolicyDriftPayload,
  PolicyType,
  PolicyVersion,
  PolicyVersionsPayload,
} from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";

const POLICY_TYPES = [
  "response_approval",
  "rbac",
  "tenant_isolation",
  "deployment_gate",
  "data_lineage",
  "federation",
] as const;

function fmt(ts?: string) {
  if (!ts) return "â€”";
  return new Date(ts).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export default function PolicyPage() {
  const [policyType, setPolicyType] = useState<PolicyType>("response_approval");

  const versionsQuery = useClientQuery<PolicyVersionsPayload>(
    ["policy", "versions", policyType],
    () => policyClient.getPolicyVersions(policyType)
  );

  const activeQuery = useClientQuery<PolicyActivePayload>(
    ["policy", "active", policyType],
    () => policyClient.getActivePolicy(policyType)
  );

  const driftQuery = useClientQuery<PolicyDriftPayload>(
    ["policy", "drift", policyType],
    () => policyClient.getPolicyDrift(policyType)
  );

  const versions: PolicyVersion[] = versionsQuery.data?.data ?? versionsQuery.data?.items ?? [];
  const active = activeQuery.data?.active;
  const driftEntries: PolicyDriftEntry[] = driftQuery.data?.data ?? driftQuery.data?.items ?? [];
  const driftCount = driftEntries.length;

  return (
    <div className="space-y-5">
      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5 shadow-chrome">
        <p className="text-xs uppercase tracking-[0.24em] text-shell-muted">Administration</p>
        <div className="mt-1 flex items-center justify-between gap-4">
          <div>
            <h2 className="text-2xl font-semibold text-shell-ink">Policy Manager</h2>
            <p className="mt-1.5 text-sm text-shell-muted">
              View active policy versions, distribution history, and node drift status.
            </p>
          </div>
          <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-shell-muted">
            {policyType.replace(/_/g, " ")}
          </Tag>
        </div>
      </Card>

      <Tabs
        selectedTabId={policyType}
        onChange={(id) => setPolicyType(id as PolicyType)}
        renderActiveTabPanelOnly
      >
        {POLICY_TYPES.map((pt) => (
          <Tab key={pt} id={pt} title={pt.replace(/_/g, " ")} />
        ))}
      </Tabs>

      <div className="grid gap-4 md:grid-cols-3">
        <MetricCard label="Active Version" value={active?.semver ?? "none"} detail={active?.policy_id} />
        <MetricCard label="Total Versions" value={versionsQuery.data?.total ?? versions.length} />
        <MetricCard
          label="Nodes Drifted"
          value={driftCount}
          detail={driftCount > 0 ? "stale acknowledged policy" : undefined}
        />
      </div>

      {activeQuery.isLoading ? (
        <LoadingState label="Loading active policy..." />
      ) : (
        <Card
          className={`bp6-card border px-5 py-4 ${
            active ? "border-nos-green/20 bg-nos-green/10" : "border-shell-border/60 bg-shell-panel/90"
          }`}
        >
          <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Active Policy</p>
          {active ? (
            <div className="mt-2 flex flex-wrap items-center gap-4">
              <div>
                <p className="text-sm font-semibold text-shell-ink">
                  {active.policy_type} v{active.semver}
                </p>
                {active.description ? <p className="mt-0.5 text-xs text-shell-muted">{active.description}</p> : null}
              </div>
              <StatusBadge label="Active" tone="success" />
              <span className="font-mono text-xs text-shell-muted/60">{active.policy_id}</span>
              {active.environment ? (
                <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] uppercase text-shell-muted">
                  {active.environment}
                </Tag>
              ) : null}
              <span className="text-xs text-shell-muted">Created {fmt(active.created_at)}</span>
            </div>
          ) : (
            <Callout intent="warning" className="bp6-callout mt-2">
              No active policy for &ldquo;{policyType}&rdquo;. Push a version via{" "}
              <code className="rounded bg-shell-panel/90 px-1 text-shell-accent">POST /api/v1/admin/policy/push</code>.
            </Callout>
          )}
        </Card>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        <SectionCard title="Version History" kicker={`${versionsQuery.data?.total ?? versions.length} versions`}>
          {versionsQuery.isLoading ? (
            <LoadingState label="Loading versions..." />
          ) : versionsQuery.error ? (
            <ErrorState message="Unable to load policy versions. Admin role required." />
          ) : versions.length === 0 ? (
            <p className="text-sm text-shell-muted">No versions found for &ldquo;{policyType}&rdquo;.</p>
          ) : (
            <div className="space-y-2">
              {versions.map((v) => (
                <Card
                  key={v.policy_id}
                  className={`bp6-card border p-3 ${
                    v.is_active ? "border-nos-green/20 bg-nos-green/10" : "border-shell-border/60 bg-shell-panel/90"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-semibold text-shell-ink">v{v.semver}</p>
                    {v.is_active ? <StatusBadge label="Active" tone="success" /> : null}
                    {v.environment ? (
                      <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] uppercase text-shell-muted">
                        {v.environment}
                      </Tag>
                    ) : null}
                    <span className="ml-auto font-mono text-xs text-shell-muted/60">{v.policy_id.slice(0, 12)}â€¦</span>
                  </div>
                  {v.description ? <p className="mt-1 text-xs text-shell-muted">{v.description}</p> : null}
                  <p className="mt-1 text-[10px] text-shell-muted/50">{fmt(v.created_at)}</p>
                </Card>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="Node Drift" kicker={driftCount ? `${driftCount} drifted` : "no drift"}>
          {driftQuery.isLoading ? (
            <LoadingState label="Checking drift..." />
          ) : driftEntries.length === 0 ? (
            <Callout intent="success" className="bp6-callout">
              All nodes in sync - no drift detected.
            </Callout>
          ) : (
            <div className="space-y-2">
              {driftEntries.map((entry, i) => (
                <Card key={`${entry.node_id}-${i}`} className="bp6-card border border-shell-muted/20 bg-shell-panel/40 p-3">
                  <div className="flex items-center justify-between gap-2">
                    <p className="truncate font-mono text-xs text-shell-ink">{entry.node_id}</p>
                    <StatusBadge label={entry.delivery_status || "drifted"} tone="warn" />
                  </div>
                  <div className="mt-1.5 space-y-0.5 text-[10px] text-shell-muted/70">
                    {entry.assigned_policy_id ? <p>Assigned: {entry.assigned_policy_id.slice(0, 16)}â€¦</p> : null}
                    {entry.acknowledged_policy_id ? <p>Running: {entry.acknowledged_policy_id.slice(0, 16)}â€¦</p> : null}
                    {entry.acknowledged_at ? <p>Last ack: {fmt(entry.acknowledged_at)}</p> : null}
                  </div>
                </Card>
              ))}
            </div>
          )}
        </SectionCard>
      </div>
    </div>
  );
}

