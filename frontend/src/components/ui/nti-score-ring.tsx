import { Card, ProgressBar, Tag } from "@blueprintjs/core";
import clsx from "clsx";

type Props = {
  score?: number | string | null;
  size?: "sm" | "md" | "lg";
};

function scoreToRisk(score: number): string {
  if (score >= 75) return "CRITICAL";
  if (score >= 50) return "HIGH";
  if (score >= 25) return "MEDIUM";
  return "LOW";
}

const RISK_CLASSES = {
  CRITICAL: "border-nos-red/40 bg-nos-red/10 text-nos-red",
  HIGH: "border-nos-orange/40 bg-nos-orange/10 text-nos-orange",
  MEDIUM: "border-nos-yellow/40 bg-nos-yellow/10 text-nos-yellow",
  LOW: "border-nos-green/40 bg-nos-green/10 text-nos-green",
};

const SIZE_CLASSES = {
  sm: "min-h-20 w-28",
  md: "min-h-24 w-32",
  lg: "min-h-28 w-36",
};

export function NtiScoreRing({ score, size = "md" }: Props) {
  const numeric = typeof score === "number" ? score : typeof score === "string" ? parseFloat(score) : NaN;
  const isValid = !Number.isNaN(numeric) && Number.isFinite(numeric);
  const display = isValid ? Math.round(numeric) : "â€”";
  const risk = isValid ? scoreToRisk(numeric) : "LOW";
  const progress = isValid ? Math.max(0, Math.min(1, numeric / 100)) : 0;

  return (
    <Card className={clsx("bp6-card border p-3 shadow-none", SIZE_CLASSES[size], RISK_CLASSES[risk as keyof typeof RISK_CLASSES])}>
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[10px] uppercase tracking-[0.18em] text-shell-muted/60">NTI</p>
          <p className="mt-1 text-2xl font-semibold leading-none text-shell-ink">{display}</p>
        </div>
        <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] uppercase tracking-[0.14em] text-shell-muted">
          {risk}
        </Tag>
      </div>
      <ProgressBar
        className="mt-3"
        value={progress}
        stripes={false}
        animate={false}
      />
      <p className="mt-2 text-[10px] uppercase tracking-[0.16em] text-shell-muted/55">
        Composite risk score
      </p>
    </Card>
  );
}
