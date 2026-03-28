"use client";

import Link from "next/link";
import { Button, Callout } from "@blueprintjs/core";

export default function NarrativeError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-5 px-4 py-16 text-center">
      <Callout intent="danger" title="Narrative Error" className="bp6-callout w-full max-w-sm">
        <p className="mt-3 text-sm text-shell-muted">
          {error?.message || "Failed to load this narrative workspace."}
        </p>
        <div className="mt-5 flex flex-col gap-2">
          <Button intent="primary" onClick={reset}>
            Retry
          </Button>
          <Link
            href="/narratives"
            className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2 text-sm text-shell-muted transition hover:bg-shell-elevated/80 hover:text-shell-ink"
          >
            Back to Narratives
          </Link>
        </div>
      </Callout>
    </div>
  );
}
