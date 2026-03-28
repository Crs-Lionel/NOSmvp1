import { Card, Spinner } from "@blueprintjs/core";

function SkeletonLine({ className = "" }: { className?: string }) {
  return <div className={`h-3 rounded bg-shell-elevated/80 ${className}`} aria-hidden="true" />;
}

export function MetricRowSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className={`grid gap-4 md:grid-cols-${count}`}>
      {Array.from({ length: count }).map((_, i) => (
        <Card key={i} className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
          <SkeletonLine className="w-20" />
          <SkeletonLine className="mt-3 h-7 w-16" />
        </Card>
      ))}
    </div>
  );
}

export function CardSkeleton({ rows = 4, title = true }: { rows?: number; title?: boolean }) {
  return (
    <Card className="bp6-card space-y-4 border border-shell-border/60 bg-shell-panel/90 p-5">
      {title ? (
        <div className="flex items-center justify-between border-b border-shell-border/60 pb-4">
          <SkeletonLine className="w-32" />
          <SkeletonLine className="w-16" />
        </div>
      ) : null}
      <div className="space-y-3">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="flex items-center gap-3 rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3">
            <div className="h-8 w-8 rounded-full bg-shell-elevated/80" aria-hidden="true" />
            <div className="flex-1 space-y-2">
              <SkeletonLine className="w-3/4" />
              <SkeletonLine className="w-1/2" />
            </div>
            <div className="h-5 w-14 rounded-full bg-shell-elevated/80" aria-hidden="true" />
          </div>
        ))}
      </div>
    </Card>
  );
}

export function CommandSkeleton() {
  return (
    <div className="space-y-5">
      <MetricRowSkeleton count={5} />
      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 px-4 py-3">
        <SkeletonLine className="mb-2 w-28" />
        <div className="h-2 w-full rounded-full bg-shell-elevated/80" aria-hidden="true" />
        <div className="mt-2 flex gap-3">
          {[1, 2, 3, 4].map((i) => (
            <SkeletonLine key={i} className="w-16" />
          ))}
        </div>
      </Card>
      <div className="grid gap-5 xl:grid-cols-[1.3fr_0.7fr]">
        <CardSkeleton rows={4} />
        <CardSkeleton rows={3} />
      </div>
    </div>
  );
}

export function NarrativeListSkeleton() {
  return (
    <div className="space-y-5">
      <div className="flex gap-2">
        {[1, 2, 3, 4, 5].map((i) => (
          <div key={i} className="h-7 w-20 rounded-full bg-shell-elevated/80" aria-hidden="true" />
        ))}
      </div>
      <MetricRowSkeleton count={4} />
      <CardSkeleton rows={6} />
    </div>
  );
}

export function WorkspaceSkeleton() {
  return (
    <div className="space-y-5">
      <Card className="bp6-card space-y-4 border border-shell-border/60 bg-shell-panel/90 p-5">
        <div className="flex items-start justify-between gap-4">
          <div className="flex-1 space-y-2">
            <SkeletonLine className="w-20" />
            <SkeletonLine className="h-6 w-80" />
            <SkeletonLine className="h-4 w-full max-w-md" />
          </div>
          <Spinner size={48} />
        </div>
        <MetricRowSkeleton count={4} />
      </Card>
      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        <CardSkeleton rows={5} />
        <div className="space-y-4">
          <CardSkeleton rows={2} title={false} />
          <CardSkeleton rows={3} title={false} />
        </div>
      </div>
    </div>
  );
}
