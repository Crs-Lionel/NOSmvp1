"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { PropsWithChildren, useEffect } from "react";
import clsx from "clsx";
import {
  Alignment,
  Button,
  Card,
  Divider,
  Navbar,
  NavbarDivider,
  NavbarGroup,
  NavbarHeading,
  Tag,
} from "@blueprintjs/core";
import { StatusBadge } from "@/components/ui/status-badge";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { GlobalSearch } from "@/components/shell/global-search";
import { CommandPaletteTrigger } from "@/components/ui/command-palette";
import { workspaceClient } from "@/lib/clients";
import { useWorkspaceStore } from "@/store/workspace-store";
import { useClientQuery } from "@/lib/queries";

const primaryNav = [
  { href: "/command", label: "Command", kicker: "Detect", icon: "search" },
  { href: "/narratives", label: "Narratives", kicker: "Triage", icon: "document" },
  { href: "/actors", label: "Actors", kicker: "Registry", icon: "person" },
  { href: "/campaigns", label: "Campaigns", kicker: "Attribution", icon: "projects" },
  { href: "/deployments", label: "Deployments", kicker: "Track", icon: "send-to" },
  { href: "/system", label: "System", kicker: "Ops", icon: "cube" },
  { href: "/admin", label: "Admin", kicker: "Config", icon: "cog" },
  { href: "/admin/federation", label: "Federation", kicker: "Network", icon: "cloud" },
];

function NarrativeContextRail({ narrativeId }: { narrativeId: number }) {
  const query = useClientQuery(
    ["ui", "narrative-ctx", narrativeId],
    () => workspaceClient.getNarrativeContext(narrativeId)
  );

  if (query.isLoading) {
    return (
      <Card className="bp6-card space-y-3 border border-shell-border/60 bg-shell-panel/90 p-4">
        <div className="h-3 w-24 rounded bg-shell-elevated/80" />
        <div className="h-4 w-40 rounded bg-shell-elevated/80" />
        <div className="h-3 w-32 rounded bg-shell-elevated/80" />
      </Card>
    );
  }

  if (!query.data) return null;

  const { narrative, trust, context } = query.data;
  const score =
    narrative.nti?.composite_score ??
    narrative.nti?.confidence ??
    narrative.confidence ??
    trust?.confidence;
  const riskTone =
    narrative.risk === "CRITICAL" ? "danger" : narrative.risk === "HIGH" ? "warn" : "neutral";

  return (
    <div className="space-y-4">
      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
        <p className="text-xs uppercase tracking-[0.18em] text-shell-ink">Active Narrative</p>
        <div className="mt-3 flex items-start gap-3">
          <NtiScoreRing score={score} size="sm" />
          <div className="min-w-0">
            <h3 className="line-clamp-3 text-sm font-semibold leading-snug text-shell-ink">
              {narrative.title}
            </h3>
            <div className="mt-2">
              <StatusBadge label={narrative.risk || "LOW"} tone={riskTone} />
            </div>
          </div>
        </div>
        {narrative.description ? (
        <p className="mt-3 line-clamp-3 text-xs text-shell-ink">{narrative.description}</p>
        ) : null}
      </Card>

      {context?.routes ? (
        <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
          <p className="text-xs uppercase tracking-[0.18em] text-shell-ink">Workspace</p>
          <div className="mt-3 flex flex-col gap-2">
            {context.routes.investigate ? (
              <Link
                href={context.routes.investigate}
                className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs text-shell-ink transition hover:bg-shell-elevated/80 hover:text-shell-ink"
              >
                Investigate â†’
              </Link>
            ) : null}
            {context.routes.respond ? (
              <Link
                href={context.routes.respond}
                className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs text-shell-ink transition hover:bg-shell-elevated/80 hover:text-shell-ink"
              >
                Respond â†’
              </Link>
            ) : null}
            {context.routes.measure ? (
              <Link
                href={context.routes.measure}
                className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2 text-xs text-shell-ink transition hover:bg-shell-elevated/80 hover:text-shell-ink"
              >
                Measure â†’
              </Link>
            ) : null}
          </div>
        </Card>
      ) : null}
    </div>
  );
}

function StaticContextRail() {
  return (
    <div className="space-y-4">
      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
        <h3 className="text-sm font-semibold text-shell-ink">Operational Flow</h3>
        <ul className="mt-3 space-y-2 text-sm text-shell-ink">
          <li>1. Detect narratives in Command</li>
          <li>2. Open a narrative to Investigate</li>
          <li>3. Build a response and deploy</li>
          <li>4. Measure outcomes and learn</li>
        </ul>
      </Card>
      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4">
        <h3 className="text-sm font-semibold text-shell-ink">Platform</h3>
        <p className="mt-2 text-sm text-shell-ink">
          Narrative OS is distributed intelligence infrastructure with sovereign control and governed federation.
        </p>
      </Card>
    </div>
  );
}

function NavItemButton({
  active,
  href,
  label,
  kicker,
  icon,
}: {
  active: boolean;
  href: string;
  label: string;
  kicker: string;
  icon: string;
}) {
  return (
    <Link href={href} className="block">
      <Button
        fill
        alignText={Alignment.LEFT}
        icon={icon as never}
        intent={active ? "primary" : undefined}
        minimal={!active}
          className={clsx(
          "justify-between rounded-2xl",
          active
            ? "bp6-intent-primary"
            : "bg-shell-panel/90 text-shell-ink hover:bg-shell-elevated/80 hover:text-shell-ink"
        )}
      >
        <span className="flex min-w-0 flex-col items-start">
          <span className="font-medium">{label}</span>
          <span className={clsx("mt-0.5 text-[10px] uppercase tracking-[0.18em]", active ? "text-shell-ink" : "text-shell-ink")}>
            {kicker}
          </span>
        </span>
      </Button>
    </Link>
  );
}

export function WorkspaceShell({ children }: PropsWithChildren) {
  const pathname = usePathname();
  const {
    activeRoleMode,
    activeWorkspace,
    presentationMode,
    selectedNarrativeId,
    setActiveWorkspace,
    setActiveRoleMode,
    togglePresentationMode,
  } = useWorkspaceStore();

  useEffect(() => {
    setActiveWorkspace(pathname?.split("/")[1] || "command");
  }, [pathname, setActiveWorkspace]);

  if (presentationMode) {
    return (
      <div className="min-h-screen bg-shell-bg">
        <Navbar className="bp6-dark border-b border-shell-border/60 bg-shell-panel/90">
          <NavbarGroup align={Alignment.LEFT}>
            <NavbarHeading>Narrative OS</NavbarHeading>
            <NavbarDivider />
            <Tag minimal className="border-shell-border/60 bg-shell-panel/90 text-shell-ink">
              Presentation Mode
            </Tag>
          </NavbarGroup>
          <NavbarGroup align={Alignment.RIGHT}>
            <Button minimal icon="cross" onClick={togglePresentationMode}>
              Exit Presentation
            </Button>
          </NavbarGroup>
        </Navbar>
        <div className="mx-auto w-full max-w-5xl px-6 py-8">{children}</div>
      </div>
    );
  }

  return (
    <div className="surface-grid min-h-screen">
      <div className="grid min-h-screen lg:grid-cols-[280px_minmax(0,1fr)_300px]">
        <aside className="border-r border-shell-border/60 bg-shell-bg/90 p-5 backdrop-blur">
          <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-4 shadow-chrome">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="text-[10px] uppercase tracking-[0.28em] text-shell-accent">Narrative OS</p>
                <h1 className="mt-1 text-lg font-semibold text-shell-ink">Operational Workspace</h1>
              </div>
              <Tag minimal className="border border-nos-green/20 bg-nos-green/10 text-shell-ink">
                Live
              </Tag>
            </div>
            <div className="mt-4 grid grid-cols-2 gap-2">
              <Card className="bp6-card border border-shell-border/60 bg-shell-elevated/60 p-3">
                <p className="text-[10px] uppercase tracking-[0.16em] text-shell-ink">Mode</p>
                <p className="mt-1 text-xs font-semibold uppercase text-shell-ink">{activeRoleMode}</p>
              </Card>
              <Card className="bp6-card border border-shell-border/60 bg-shell-elevated/60 p-3">
                <p className="text-[10px] uppercase tracking-[0.16em] text-shell-ink">Deck</p>
                <p className="mt-1 text-xs font-semibold uppercase text-shell-ink">{activeWorkspace}</p>
              </Card>
            </div>
          </Card>

          <nav className="mt-6 space-y-1.5">
            {primaryNav.map((item) => {
              const active = pathname === item.href || pathname?.startsWith(`${item.href}/`);
              return (
                <NavItemButton
                  key={item.href}
                  active={active}
                  href={item.href}
                  label={item.label}
                  kicker={item.kicker}
                  icon={item.icon}
                />
              );
            })}
          </nav>

          <Card className="bp6-card mt-4 border border-shell-border/60 bg-shell-panel/90 p-3">
            <div className="flex items-center gap-2">
              <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-nos-green/70" />
              <span className="text-[10px] uppercase tracking-[0.16em] text-shell-ink">
                On-Prem Â· Sovereign
              </span>
            </div>
            <p className="mt-0.5 truncate font-mono text-[9px] text-shell-ink">nodeÂ·nosÂ·local</p>
          </Card>

          <Card className="bp6-card mt-3 border border-shell-border/60 bg-shell-panel/90 p-4">
            <p className="text-xs uppercase tracking-[0.18em] text-shell-ink">Role Mode</p>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {(["analyst", "executive", "operator", "admin"] as const).map((mode) => (
                <Button
                  key={mode}
                  fill
                  minimal={activeRoleMode !== mode}
                  intent={activeRoleMode === mode ? "primary" : "none"}
                  className="rounded-xl"
                  onClick={() => setActiveRoleMode(mode)}
                >
                  {mode}
                </Button>
              ))}
            </div>
            <Button
              fill
              minimal
              className="mt-3 rounded-xl"
              onClick={togglePresentationMode}
            >
              Presentation: {presentationMode ? "On" : "Off"}
            </Button>
          </Card>
        </aside>

        <main className="min-w-0 px-4 py-4 lg:px-6">
          <Card className="bp6-card border border-shell-border/60 bg-shell-bg/60 p-4 shadow-chrome backdrop-blur">
            <Navbar className="bp6-dark border-0 bg-transparent p-0">
              <NavbarGroup align={Alignment.LEFT}>
                <div>
                  <p className="text-[10px] uppercase tracking-[0.28em] text-shell-ink">Mission Flow</p>
                  <div className="mt-1 flex flex-wrap items-center gap-2">
                    <h2 className="text-2xl font-semibold capitalize text-shell-ink">{activeWorkspace}</h2>
                    <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-shell-ink">
                      Analyst Desktop
                    </Tag>
                  </div>
                </div>
              </NavbarGroup>
              <NavbarGroup align={Alignment.RIGHT}>
                <CommandPaletteTrigger />
                <div className="ml-2">
                  <GlobalSearch />
                </div>
              </NavbarGroup>
            </Navbar>

            <Divider className="my-4 border-shell-border/60" />

            <div className="flex flex-wrap gap-2">
              {buildBreadcrumbParts(pathname || "/").map((part, index) => (
                <Tag key={`${part}-${index}`} minimal className="border border-shell-border/60 bg-shell-elevated/60 text-shell-ink">
                  {part}
                </Tag>
              ))}
            </div>

            <div className="mt-4 grid gap-2 md:grid-cols-3">
              <Card className="bp6-card border border-shell-border/60 bg-shell-elevated/60 p-3">
                <p className="text-[10px] uppercase tracking-[0.16em] text-shell-ink">Primary Deck</p>
                <p className="mt-1 text-sm font-semibold capitalize text-shell-ink">{activeWorkspace}</p>
              </Card>
              <Card className="bp6-card border border-shell-border/60 bg-shell-elevated/60 p-3">
                <p className="text-[10px] uppercase tracking-[0.16em] text-shell-ink">Breadcrumb</p>
                <p className="mt-1 truncate text-sm text-shell-ink">{buildBreadcrumb(pathname || "/")}</p>
              </Card>
              <Card className="bp6-card border border-shell-border/60 bg-shell-elevated/60 p-3">
                <p className="text-[10px] uppercase tracking-[0.16em] text-shell-ink">Context Lock</p>
                <p className="mt-1 text-sm text-shell-ink">
                  {selectedNarrativeId ? `Narrative ${selectedNarrativeId}` : "Global workspace"}
                </p>
              </Card>
            </div>

            <div className="mt-5">{children}</div>
          </Card>
        </main>

        <aside className="border-l border-shell-border/60 bg-shell-bg/80 p-5 backdrop-blur">
          <p className="text-xs uppercase tracking-[0.24em] text-shell-ink">Context Rail</p>
          <div className="sticky top-5 mt-4">
            {selectedNarrativeId ? (
              <NarrativeContextRail narrativeId={selectedNarrativeId} />
            ) : (
              <StaticContextRail />
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}

function buildBreadcrumb(pathname: string) {
  const parts = pathname.split("/").filter(Boolean);
  return parts.length ? parts.join(" / ") : "command";
}

function buildBreadcrumbParts(pathname: string) {
  const parts = pathname.split("/").filter(Boolean);
  return parts.length ? parts : ["command"];
}
