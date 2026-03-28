"use client";

import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ReferenceLine,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts";
import { useState } from "react";

type TrajectoryPoint = {
  date?: string;
  timestamp?: string;
  nti_score?: number;
  composite_score?: number;
  velocity?: number;
  label?: string;
};

type LifecycleEvent = {
  stage?: string;
  lifecycle_stage?: string;
  timestamp?: string;
  created_at?: string;
  transition_reason?: string;
};

type DeploymentMark = {
  id: number;
  created_at?: string;
  channel?: string;
  deployment_status?: string;
};

type TimelineProps = {
  trajectory?: TrajectoryPoint[];
  lifecycle?: LifecycleEvent[];
  deployments?: DeploymentMark[];
};

const STAGE_COLOR: Record<string, string> = {
  EMERGING: "#ffee32",  // yellow
  GROWING:  "#ff9e00",  // orange
  PEAK:     "#e3170a",  // red
  DECLINING:"#ff9e00",  // orange (fading)
  DORMANT:  "#888888",  // grey
  ACTIVE:   "#70e000",  // green
  RESOLVED: "#70e000",  // green
};

const RANGE_OPTIONS = [
  { label: "7d",  days: 7 },
  { label: "30d", days: 30 },
  { label: "90d", days: 90 },
  { label: "All", days: 0 },
];

function formatDate(d: string) {
  return new Date(d).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function normalisePoints(trajectory: TrajectoryPoint[]): Array<{ date: string; nti: number; velocity: number }> {
  return trajectory
    .filter((p) => p.date || p.timestamp)
    .map((p) => ({
      date: (p.date ?? p.timestamp)!,
      nti: Math.round(p.nti_score ?? p.composite_score ?? 0),
      velocity: p.velocity ?? 0,
    }))
    .sort((a, b) => a.date.localeCompare(b.date));
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function CustomTooltip({ active, payload, label }: any) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-shell-border/60 bg-shell-panel px-3 py-2 text-xs shadow-lg">
      <p className="font-semibold text-shell-ink mb-1">{label ? formatDate(label) : ""}</p>
      {payload.map((entry: { name: string; value: number; color: string }, i: number) => (
        <p key={i} style={{ color: entry.color }}>
          {entry.name}: {entry.value}
        </p>
      ))}
    </div>
  );
}

export function NarrativeTimeline({ trajectory = [], lifecycle = [], deployments = [] }: TimelineProps) {
  const [range, setRange] = useState(30);

  const allPoints = normalisePoints(trajectory);

  const cutoff = range === 0
    ? null
    : new Date(Date.now() - range * 24 * 60 * 60 * 1000).toISOString();

  const points = cutoff
    ? allPoints.filter((p) => p.date >= cutoff)
    : allPoints;

  const deployLines = deployments
    .filter((d) => d.created_at && (cutoff ? d.created_at >= cutoff : true))
    .map((d) => ({ date: d.created_at!, channel: d.channel ?? "deploy" }));

  const lifecycleEvents = lifecycle
    .map((l) => ({
      date: l.timestamp ?? l.created_at ?? "",
      stage: (l.lifecycle_stage ?? l.stage ?? "").toUpperCase(),
      reason: l.transition_reason,
    }))
    .filter((l) => l.date && (cutoff ? l.date >= cutoff : true));

  if (points.length === 0 && allPoints.length === 0) {
    return (
      <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 px-5 py-8 text-center">
        <p className="text-xs text-shell-muted/60">
          No trajectory data yet. Run a response pipeline to generate NTI history.
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-shell-border/60 px-4 py-2">
        <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">
          NTI Trajectory
        </p>
        <div className="flex gap-1">
          {RANGE_OPTIONS.map((opt) => (
            <button
              key={opt.label}
              type="button"
              onClick={() => setRange(opt.days)}
              className={`rounded-lg px-2.5 py-0.5 text-[10px] transition-colors ${
                range === opt.days
                  ? "bg-shell-elevated/85 text-shell-ink"
                  : "text-shell-muted/50 hover:text-shell-muted"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Chart */}
      <div className="px-2 py-3" style={{ height: 160 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={points} margin={{ top: 8, right: 16, left: -20, bottom: 0 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.05)" vertical={false} />
            <XAxis
              dataKey="date"
              tickFormatter={formatDate}
              tick={{ fontSize: 9, fill: "#666" }}
              axisLine={false}
              tickLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              domain={[0, 100]}
              tick={{ fontSize: 9, fill: "#666" }}
              axisLine={false}
              tickLine={false}
              tickCount={5}
            />
            <Tooltip content={<CustomTooltip />} />

            {/* Risk tier reference lines */}
            <ReferenceLine y={75} stroke="rgba(227,23,10,0.35)" strokeDasharray="4 3" label={{ value: "CRITICAL", fill: "rgba(227,23,10,0.6)", fontSize: 8, position: "right" }} />
            <ReferenceLine y={55} stroke="rgba(255,158,0,0.25)"  strokeDasharray="4 3" label={{ value: "HIGH", fill: "rgba(255,158,0,0.5)", fontSize: 8, position: "right" }} />

            {/* Deployment markers */}
            {deployLines.map((d, i) => (
              <ReferenceLine
                key={i}
                x={d.date}
                stroke="rgba(212,212,212,0.35)"
                strokeDasharray="3 3"
                label={{ value: "â–²", fill: "rgba(212,212,212,0.6)", fontSize: 9, position: "top" }}
              />
            ))}

            {/* Lifecycle stage markers */}
            {lifecycleEvents.map((l, i) => (
              <ReferenceLine
                key={`lc-${i}`}
                x={l.date}
                stroke={(STAGE_COLOR[l.stage] ?? "#555") + "44"}
                strokeWidth={1}
              />
            ))}

            <Line
              type="monotone"
              dataKey="nti"
              name="NTI Score"
              stroke="#d4d4d4"
              strokeWidth={1.5}
              dot={false}
              activeDot={{ r: 3, fill: "#d4d4d4", stroke: "#0a0a0a", strokeWidth: 1 }}
            />
            <Line
              type="monotone"
              dataKey="velocity"
              name="Velocity"
              stroke="rgba(148,163,184,0.45)"
              strokeWidth={1}
              dot={false}
              strokeDasharray="4 3"
            />
          </LineChart>
        </ResponsiveContainer>
      </div>

      {/* Legend */}
      <div className="border-t border-shell-border/60 px-4 py-2 flex flex-wrap gap-4 text-[10px] text-shell-muted/60">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-px w-5 bg-shell-accent" />
          NTI Score
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-px w-5 border-t border-dashed border-shell-muted/40" />
          Velocity
        </span>
        {deployLines.length > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="text-shell-muted/60">â–²</span>
            Deployment ({deployLines.length})
          </span>
        )}
        {lifecycleEvents.length > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-3 w-px bg-shell-muted/30" />
            Stage transition
          </span>
        )}
        <span className="flex items-center gap-1.5">
          <span className="text-nos-red/70">â€”</span>
          Critical (75)
        </span>
        {points.length === 0 && allPoints.length > 0 && (
          <span className="ml-auto text-shell-muted/40">
            No data in {RANGE_OPTIONS.find((o) => o.days === range)?.label} window
          </span>
        )}
      </div>
    </div>
  );
}
