import { Spinner } from "@blueprintjs/core";

export function LoadingState({ label = "Loading workspace..." }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 rounded-3xl border border-dashed border-shell-border/60 bg-shell-panel/90 p-8 text-sm text-shell-muted">
      <Spinner size={20} />
      <span>{label}</span>
    </div>
  );
}
