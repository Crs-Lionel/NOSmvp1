import { Card, Tag } from "@blueprintjs/core";

type MetricCardProps = {
  label: string;
  value: string | number;
  detail?: string;
};

export function MetricCard({ label, value, detail }: MetricCardProps) {
  return (
    <Card className="bp6-card metric-card bg-shell-panel/90 p-4">
      <div className="flex items-center gap-2">
        <span className="h-1.5 w-1.5 rounded-full bg-shell-elevated" />
        <Tag minimal className="bp6-minimal metric-label">
          {label}
        </Tag>
      </div>
      <p className="mt-3 text-3xl font-semibold leading-none text-shell-ink">{value}</p>
      {detail ? <p className="mt-2 text-xs text-shell-muted/80">{detail}</p> : null}
    </Card>
  );
}
