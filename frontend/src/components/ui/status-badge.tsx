import clsx from "clsx";
import { Tag } from "@blueprintjs/core";

type StatusBadgeProps = {
  label: string;
  tone?: "neutral" | "warn" | "danger" | "success";
};

export function StatusBadge({ label, tone = "neutral" }: StatusBadgeProps) {
  return (
    <Tag
      minimal
      className={clsx(
        "bp6-minimal status-badge",
        tone === "warn" && "border-shell-warning/30 bg-shell-warning/10 text-shell-warning",
        tone === "danger" && "border-shell-danger/30 bg-shell-danger/10 text-shell-danger",
        tone === "success" && "border-shell-success/30 bg-shell-success/10 text-shell-success",
        tone === "neutral" && "border-shell-border/60 bg-shell-panel/90 text-shell-ink"
      )}
    >
      {label}
    </Tag>
  );
}

