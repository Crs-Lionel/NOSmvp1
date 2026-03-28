"use client";

import { useEffect } from "react";
import { Button, Callout } from "@blueprintjs/core";

export default function RootError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("[NarrativeOS]", error);
  }, [error]);

  return (
    <div className="flex min-h-[60vh] items-center justify-center px-6">
      <Callout intent="danger" title="System Error" className="bp6-callout w-full max-w-md">
        <p className="mt-2 text-sm text-shell-muted">
          {error?.message || "An unexpected error occurred. The team has been notified."}
        </p>
        {error?.digest ? (
          <p className="mt-3 font-mono text-xs text-shell-muted/60">Ref: {error.digest}</p>
        ) : null}
        <div className="mt-5">
          <Button intent="primary" onClick={reset}>
            Try again
          </Button>
        </div>
      </Callout>
    </div>
  );
}
