"use client";

import { useState } from "react";

type SignalBarProps = {
  label: string;
  value: number;      // 0â€“1 normalized
  contribution: number; // 0â€“100
  weight?: number;
  description?: string;
};

const SIGNAL_LABELS: Record<string, string> = {
  cib: "CIB",
  velocity: "Velocity",
  source_unreliability: "Src. Unreliability",
  actor_risk: "Actor Risk",
  platform_spread: "Platform Spread",
  persistence: "Persistence",
  recency_decay: "Recency",
};

const SIGNAL_DESCRIPTIONS: Record<string, string> = {
  cib: "Coordinated Inauthentic Behavior â€” simultaneous cross-platform amplification by non-organic accounts.",
  velocity: "Rate of spread across platforms. High velocity signals viral amplification.",
  source_unreliability: "Weighted unreliability score of sources citing this narrative.",
  actor_risk: "Maximum risk score across all attributed actors promoting this narrative.",
  platform_spread: "Number of distinct platforms on which the narrative is active.",
  persistence: "Duration the narrative has been active. Long-lived narratives score higher.",
  recency_decay: "Recency modifier â€” recent activity amplifies score, dormancy decays it.",
};

function contributionColor(contribution: number) {
  if (contribution >= 15) return "bg-shell-danger";
  if (contribution >= 8) return "bg-shell-warning";
  if (contribution >= 3) return "bg-shell-warning/70";
  return "bg-shell-success";
}

export function SignalBar({ label, value, contribution, weight, description }: SignalBarProps) {
  const [hovered, setHovered] = useState(false);
  const displayLabel = SIGNAL_LABELS[label] || label;
  const barWidth = `${Math.min(Math.max(value * 100, 2), 100)}%`;
  const color = contributionColor(contribution);
  const tooltip = description ?? SIGNAL_DESCRIPTIONS[label];

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between text-xs">
        <div className="flex items-center gap-1.5 relative">
          <span className="text-shell-muted">{displayLabel}</span>
          {tooltip && (
            <button
              type="button"
              className="rounded-full w-3.5 h-3.5 border border-shell-border/70 bg-shell-panel/90 text-[9px] text-shell-muted/50 flex items-center justify-center hover:border-shell-border/90 hover:text-shell-muted transition-colors"
              onMouseEnter={() => setHovered(true)}
              onMouseLeave={() => setHovered(false)}
              aria-label={`Info: ${displayLabel}`}
            >
              ?
            </button>
          )}
          {hovered && tooltip && (
            <div className="absolute left-0 top-6 z-20 w-52 rounded-xl border border-shell-border/70 bg-shell-panel px-3 py-2 text-[10px] text-shell-muted shadow-lg leading-relaxed">
              {tooltip}
              {weight != null && (
                <p className="mt-1 text-shell-muted/50">Weight: {(weight * 100).toFixed(0)}%</p>
              )}
            </div>
          )}
        </div>
        <span className="font-semibold text-shell-ink tabular-nums">
          +{contribution.toFixed(1)}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-shell-elevated/80">
        <div className={`h-full rounded-full transition-all ${color}`} style={{ width: barWidth }} />
      </div>
    </div>
  );
}

export function NtiSignalBreakdown({
  drivers,
  missingSignals,
  tier,
  confidence,
  computedAt,
}: {
  drivers: Array<{ signal: string; normalized: number; contribution: number; description?: string; weight: number }>;
  missingSignals?: string[];
  tier?: string;
  confidence?: number | null;
  computedAt?: string | null;
}) {
  const sorted = [...drivers].sort((a, b) => b.contribution - a.contribution);

  // Calibration staleness: warn if > 7 days
  const ageMs = computedAt ? Date.now() - new Date(computedAt).getTime() : null;
  const staleCalibration = ageMs != null && ageMs > 7 * 86_400_000;

  // Confidence band
  const confPct = confidence != null ? Math.round(Number(confidence) * 100) : null;
  const confColor =
    confPct == null
      ? "text-shell-muted/50"
      : confPct >= 75
        ? "text-shell-success"
        : confPct >= 50
          ? "text-shell-warning"
          : "text-shell-warning";

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Signal Breakdown</p>
        <div className="flex items-center gap-2">
          {confPct != null && (
            <span className={`text-[10px] font-semibold ${confColor}`}>
              {confPct}% conf.
            </span>
          )}
          {tier && (
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide border ${
                tier === "CRITICAL"
                  ? "border-shell-danger/60 text-shell-danger"
                  : tier === "HIGH"
                    ? "border-shell-warning/60 text-shell-warning"
                    : tier === "MEDIUM"
                      ? "border-shell-warning/60 text-shell-warning"
                      : "border-shell-success/60 text-shell-success"
              }`}
            >
              {tier}
            </span>
          )}
        </div>
      </div>

      {staleCalibration && (
        <div className="rounded-xl border border-shell-warning/30 bg-shell-warning/8 px-3 py-2 text-[10px] text-shell-warning">
          Calibration data is {Math.floor(ageMs! / 86_400_000)}d old â€” scores may drift from ground truth.
          Re-run NTI pipeline to refresh.
        </div>
      )}

      <div className="space-y-2.5">
        {sorted.map((d) => (
          <SignalBar
            key={d.signal}
            label={d.signal}
            value={d.normalized}
            contribution={d.contribution}
            weight={d.weight}
            description={d.description}
          />
        ))}
      </div>

      {(missingSignals || []).length > 0 && (
        <div className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2">
          <p className="text-[10px] uppercase tracking-wide text-shell-muted">Missing signals</p>
          <p className="mt-1 text-xs text-shell-muted/60">
            {missingSignals!.join(", ")}
          </p>
          <p className="mt-1 text-[10px] text-shell-muted/40">
            Missing signals default to 0 â€” score is conservative.
          </p>
        </div>
      )}
    </div>
  );
}
