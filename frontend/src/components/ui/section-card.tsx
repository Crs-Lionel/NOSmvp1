import { PropsWithChildren } from "react";
import { Card, Tag } from "@blueprintjs/core";

type SectionCardProps = PropsWithChildren<{
  title: string;
  kicker?: string;
  aside?: React.ReactNode;
}>;

export function SectionCard({ title, kicker, aside, children }: SectionCardProps) {
  return (
    <Card className="bp6-card section-card bg-shell-panel/90 p-5 shadow-chrome">
      <div className="mb-4 flex items-start justify-between gap-4 border-b border-shell-border/40 pb-4">
        <div className="min-w-0">
          {kicker ? (
            <div className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 rounded-full bg-shell-accent/80" />
              <Tag minimal className="bp6-minimal section-kicker">
                {kicker}
              </Tag>
            </div>
          ) : null}
          <h2 className="mt-2 text-xl font-semibold leading-tight text-shell-ink">{title}</h2>
        </div>
        {aside ? <div className="shrink-0">{aside}</div> : null}
      </div>
      {children}
    </Card>
  );
}
