"use client";

import { useEffect, useState } from "react";
import { Button, Card, Callout, FormGroup, InputGroup, Slider, Switch, Tag } from "@blueprintjs/core";
import { adminClient } from "@/lib/clients";
import type {
  ActionStatusResult,
  EmptyActionRequest,
  NtiWeightsPayload,
  SaveNtiWeightsRequest,
  WeightMap,
} from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";

const SIGNALS = [
  { key: "cib", label: "CIB", description: "Coordinated Inauthentic Behavior" },
  { key: "velocity", label: "Velocity", description: "Spread rate across platforms" },
  { key: "source_unreliability", label: "Source Reliability", description: "Source trust & credibility score" },
  { key: "actor_risk", label: "Actor Risk", description: "Risk score of attributed actors" },
  { key: "platform_spread", label: "Platform Spread", description: "Cross-platform propagation" },
  { key: "persistence", label: "Persistence", description: "Sustained presence over time" },
  { key: "recency_decay", label: "Recency Decay", description: "Age-based score reduction" },
] as const;

function WeightSlider({
  signal,
  value,
  onChange,
}: {
  signal: (typeof SIGNALS)[number];
  value: number;
  onChange: (v: number) => void;
}) {
  const pct = Math.round(value * 100);
  const tone = pct >= 30 ? "danger" : pct >= 15 ? "warn" : "success";

  return (
    <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-shell-ink">{signal.label}</p>
          <p className="text-[10px] text-shell-muted">{signal.description}</p>
        </div>
        <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-xs text-shell-muted">
          {pct}%
        </Tag>
      </div>
      <Slider
        className="mt-4"
        min={0}
        max={1}
        stepSize={0.01}
        labelRenderer={false}
        showTrackFill
        value={value}
        onChange={onChange}
      />
      <StatusBadge label={tone.toUpperCase()} tone={tone} />
    </Card>
  );
}

export default function NtiWeightsPage() {
  const query = useClientQuery<NtiWeightsPayload>(["nti", "weights"], () => adminClient.getNtiWeights());
  const [weights, setWeights] = useState<WeightMap>({});
  const [name, setName] = useState("");
  const [notes, setNotes] = useState("");
  const [activate, setActivate] = useState(true);

  useEffect(() => {
    if (query.data?.active?.weights) {
      setWeights({ ...query.data.active.weights });
      setName(`calibrated_v${Date.now().toString().slice(-4)}`);
    }
  }, [query.data]);

  const saveAction = useApiActionFn<ActionStatusResult, SaveNtiWeightsRequest>(
    adminClient.saveNtiWeights,
    [["nti", "weights"]],
    { success: "Weight set saved." }
  );

  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  const sumOk = Math.abs(sum - 1) < 0.02;

  if (query.isLoading) return <LoadingState label="Loading NTI weights..." />;
  if (query.error || !query.data) return <ErrorState message="NTI weights unavailable. Admin access required." />;

  const { active, all_sets } = query.data;

  return (
    <div className="space-y-5">
      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5 shadow-chrome">
        <p className="text-xs uppercase tracking-[0.24em] text-shell-muted">Administration</p>
        <h2 className="mt-1 text-2xl font-semibold text-shell-ink">NTI Weight Editor</h2>
        <p className="mt-1.5 text-sm text-shell-muted">
          Adjust the contribution of each signal to the composite NTI score. Weights should sum to 1.
        </p>
      </Card>

      <div className="grid gap-4 md:grid-cols-3">
        <MetricCard label="Active Set" value={active.name || "default"} />
        <MetricCard label="Saved Sets" value={all_sets.length} />
        <MetricCard
          label="Current Sum"
          value={`${(sum * 100).toFixed(1)}%`}
          detail={sumOk ? "âœ“ valid" : "âš  should equal 100%"}
        />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
        <SectionCard title="Signal Weights" kicker={`Active: ${active.name}`}>
          <div className="space-y-5">
            <div className="grid gap-4 lg:grid-cols-2">
              {SIGNALS.map((sig) => (
                <WeightSlider
                  key={sig.key}
                  signal={sig}
                  value={weights[sig.key] ?? 0}
                  onChange={(v) => setWeights((prev) => ({ ...prev, [sig.key]: v }))}
                />
              ))}
            </div>

            <Callout
              intent={sumOk ? "success" : "warning"}
              className="bp6-callout flex items-center justify-between"
            >
              <span>Weight sum</span>
              <span className="font-semibold tabular-nums">{(sum * 100).toFixed(1)}%</span>
            </Callout>

            <div className="space-y-3 border-t border-shell-border/60 pt-4">
              <FormGroup label="Weight Set Name" labelInfo="required">
                <InputGroup
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Weight set name (e.g. calibrated_v2)"
                  fill
                />
              </FormGroup>
              <FormGroup label="Notes" labelInfo="optional">
                <InputGroup
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Notes (optional - e.g. Increased CIB after Q1 feedback)"
                  fill
                />
              </FormGroup>
              <Switch
                checked={activate}
                onChange={(e) => setActivate((e.target as HTMLInputElement).checked)}
                label="Activate immediately after saving"
              />
              <Button
                intent="primary"
                fill
                large
                disabled={!name.trim() || saveAction.isPending || saveAction.isSuccess}
                onClick={() => saveAction.mutate({ name: name.trim(), weights, notes, activate })}
              >
                {saveAction.isPending ? "Saving..." : saveAction.isSuccess ? "Saved" : "Save Weight Set"}
              </Button>
              {saveAction.data?.detail ? <p className="text-xs text-nos-green">{saveAction.data.detail}</p> : null}
            </div>
          </div>
        </SectionCard>

        <SectionCard title="Saved Sets" kicker={`${all_sets.length} sets`}>
          {all_sets.length === 0 ? (
            <p className="text-sm text-shell-muted">No saved weight sets yet.</p>
          ) : (
            <div className="space-y-3">
              {all_sets.map((ws) => (
                <Card
                  key={ws.name}
                  className={`bp6-card space-y-2 border p-4 ${
                    ws.name === active.name || ws.is_active ? "border-shell-accent/30 bg-shell-accent/5" : "border-shell-border/60 bg-shell-panel/90"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="truncate text-sm font-semibold text-shell-ink">{ws.name}</p>
                    {(ws.name === active.name || ws.is_active) ? <StatusBadge label="Active" tone="success" /> : null}
                  </div>
                  {ws.notes ? <p className="line-clamp-2 text-xs text-shell-muted/70">{ws.notes}</p> : null}
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(ws.weights).map(([k, v]) => (
                      <Tag key={k} minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] text-shell-muted">
                        {k}: {(v * 100).toFixed(0)}%
                      </Tag>
                    ))}
                  </div>
                  <div className="flex gap-2">
                    <Button minimal onClick={() => setWeights({ ...ws.weights })}>
                      Load into editor
                    </Button>
                    {ws.name !== active.name && !ws.is_active ? (
                      <ActivateButton name={ws.name} invalidateKey={["nti", "weights"]} />
                    ) : null}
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

function ActivateButton({ name, invalidateKey }: { name: string; invalidateKey: unknown[] }) {
  const action = useApiActionFn<ActionStatusResult, EmptyActionRequest>(
    (body) => adminClient.activateNtiWeights(name, body),
    [invalidateKey],
    { success: `"${name}" is now active.` }
  );
  return (
    <Button
      intent="success"
      minimal
      disabled={action.isPending || action.isSuccess}
      onClick={() => action.mutate({})}
    >
      {action.isPending ? "Activating..." : action.isSuccess ? "Activated" : "Activate"}
    </Button>
  );
}
