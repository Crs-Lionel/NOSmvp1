import Link from "next/link";
import { Callout } from "@blueprintjs/core";

export default function NotFound() {
  return (
    <div className="flex min-h-[60vh] items-center justify-center px-6">
      <Callout intent="warning" title="Page not found" className="bp6-callout w-full max-w-sm">
        <p className="mt-2 text-sm text-shell-muted">
          This route does not exist in the operational workspace.
        </p>
        <Link
          href="/command"
          className="mt-5 inline-flex rounded-xl border border-shell-border/60 bg-shell-panel/90 px-5 py-2.5 text-sm text-shell-muted transition hover:bg-shell-elevated/80 hover:text-shell-ink"
        >
          Return to Command
        </Link>
      </Callout>
    </div>
  );
}
