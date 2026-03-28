import { PropsWithChildren } from "react";
import { Card, Tag } from "@blueprintjs/core";

type PageHeroProps = PropsWithChildren<{
  kicker: string;
  title: string;
  description?: string;
  aside?: React.ReactNode;
}>;

type HeroChipProps = {
  label: string;
  value: string;
  tone?: "neutral" | "success" | "warn" | "danger";
};

export function PageHero({ kicker, title, description, aside, children }: PageHeroProps) {
  return (
    <Card className="bp6-card hero-card bg-shell-panel/90 p-6 shadow-chrome">
      <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
        <div className="max-w-3xl">
          <Tag minimal className="bp6-minimal hero-kicker">
            {kicker}
          </Tag>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-shell-ink">{title}</h1>
          {description ? (
            <p className="mt-2 max-w-2xl text-sm leading-relaxed text-shell-muted">{description}</p>
          ) : null}
        </div>
        {aside ? <div>{aside}</div> : null}
      </div>
      {children ? <div className="mt-5">{children}</div> : null}
    </Card>
  );
}

export function HeroChip({ label, value, tone = "neutral" }: HeroChipProps) {
  const toneMap = {
    neutral: "border-shell-border/60 bg-shell-panel/90 text-shell-ink",
    success: "border-shell-success/20 bg-shell-success/10 text-shell-success",
    warn: "border-shell-warning/30 bg-shell-warning/10 text-shell-warning",
    danger: "border-shell-danger/20 bg-shell-danger/10 text-shell-danger",
  };

  return (
    <Tag minimal className={`hero-chip font-medium ${toneMap[tone]}`}>
      {label}: {value}
    </Tag>
  );
}
