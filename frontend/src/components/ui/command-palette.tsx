"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Button,
  Dialog,
  Divider,
  Icon,
  InputGroup,
  Menu,
  MenuItem,
  Spinner,
} from "@blueprintjs/core";
import { workspaceClient } from "@/lib/clients";
import type { SearchPayload, SearchResult } from "@/lib/contracts";

type PaletteEntry = {
  label: string;
  kicker?: string;
  href: string;
  icon?: string;
  risk?: string;
  score?: number;
  description?: string;
};

const QUICK_ACTIONS: PaletteEntry[] = [
  { label: "Command Center", kicker: "Detect", href: "/command", icon: "search" },
  { label: "Narratives", kicker: "Triage", href: "/narratives", icon: "document" },
  { label: "Actors", kicker: "Registry", href: "/actors", icon: "person" },
  { label: "Campaigns", kicker: "Attribution", href: "/campaigns", icon: "projects" },
  { label: "Approval Queue", kicker: "Respond", href: "/narratives?filter=pending", icon: "tick" },
  { label: "Deployments", kicker: "Track", href: "/deployments", icon: "send-to" },
  { label: "System", kicker: "Ops", href: "/system", icon: "cube" },
  { label: "Admin", kicker: "Config", href: "/admin", icon: "cog" },
  { label: "Federation", kicker: "Network", href: "/admin/federation", icon: "cloud" },
];

function riskToColor(risk?: string) {
  if (risk === "CRITICAL") return "text-nos-red";
  if (risk === "HIGH") return "text-nos-orange";
  if (risk === "MEDIUM") return "text-nos-yellow";
  return "text-nos-green";
}

function typeHref(result: SearchResult): string {
  const id = result.id;
  if (result.type === "actor" || result.type === "political_actor") return `/actors/${id}`;
  if (result.type === "campaign") return `/campaigns/${id}`;
  return `/narratives/${id}/investigate`;
}

function typeIcon(type: string) {
  if (type === "narrative") return "document";
  if (type === "actor" || type === "political_actor") return "person";
  if (type === "campaign") return "projects";
  return "dot";
}

export function CommandPalette() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const items = useMemo<PaletteEntry[]>(
    () =>
      query.trim().length === 0
        ? QUICK_ACTIONS
        : results.map((r) => ({
            label: r.label ?? r.title ?? String(r.id),
            kicker: r.type.replace(/_/g, " ").toUpperCase(),
            href: typeHref(r),
            icon: typeIcon(r.type),
            risk: r.risk,
            score: r.nti_score ?? r.composite_score,
            description: r.description,
          })),
    [query, results]
  );

  const search = useCallback(async (q: string) => {
    if (!q.trim()) {
      setResults([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const data: SearchPayload = await workspaceClient.searchOntology(q, 10);
      const flat = [
        ...(data.results ?? []),
        ...(data.items ?? []),
        ...(data.narratives ?? []),
        ...(data.actors ?? []),
      ].filter((result, index, array) => array.findIndex((item) => String(item.id) === String(result.id)) === index);
      setResults(flat);
    } catch {
      setResults([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => search(query), 280);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [query, search]);

  useEffect(() => {
    setActiveIndex(0);
  }, [items.length]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((value) => !value);
      }
      if (e.key === "Escape") setOpen(false);
    }

    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setResults([]);
    setActiveIndex(0);
    setTimeout(() => inputRef.current?.focus(), 30);
  }, [open]);

  function navigate(href: string) {
    setOpen(false);
    router.push(href);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((i) => Math.min(i + 1, items.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      const item = items[activeIndex];
      if (item) navigate(item.href);
    }
  }

  if (!open) return null;

  return (
    <Dialog
      isOpen={open}
      onClose={() => setOpen(false)}
      canEscapeKeyClose
      canOutsideClickClose
      title="Command Palette"
      icon="search"
      className="bp6-dark"
      style={{ width: "min(42rem, calc(100vw - 2rem))" }}
    >
      <div className="space-y-4 p-4">
        <InputGroup
          inputRef={inputRef}
          large
          leftIcon="search"
          rightElement={
            <div className="flex items-center gap-2 pr-2">
              {loading ? <Spinner size={14} intent="none" /> : null}
              <kbd className="rounded border border-shell-border/60 bg-shell-panel/90 px-1.5 py-0.5 text-[10px] text-shell-ink">
                ESC
              </kbd>
            </div>
          }
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Search narratives, actors, campaigns..."
          autoComplete="off"
          spellCheck={false}
        />

        <div className="flex items-center justify-between">
          <p className="text-[10px] uppercase tracking-[0.18em] text-shell-ink">
            {query.trim()
              ? results.length > 0
                ? `${results.length} results`
                : loading
                  ? "searching..."
                  : "no results"
              : "Quick Navigate"}
          </p>
          <p className="text-[10px] uppercase tracking-[0.18em] text-shell-ink">
            Cmd K / Ctrl K
          </p>
        </div>

        <Divider />

        <div className="max-h-72 overflow-y-auto">
          {items.length === 0 && !loading && query.trim() ? (
            <div className="py-6 text-center text-sm text-shell-ink">
              No results for "{query}"
            </div>
          ) : (
            <Menu className="bp6-menu">
              {items.map((item, i) => {
                const active = i === activeIndex;
                return (
                  <MenuItem
                    key={`${item.href}-${i}`}
                    active={active}
                    onClick={() => navigate(item.href)}
                    onMouseEnter={() => setActiveIndex(i)}
                    text={
                      <div className="flex min-w-0 items-center gap-3">
                        <Icon icon={(item.icon ?? "circle") as never} size={14} className="shrink-0 text-shell-ink" />
                        <span className="min-w-0">
                          <span className="block truncate text-sm text-shell-ink">{item.label}</span>
                          {item.description ? (
                            <span className="mt-0.5 block truncate text-[11px] text-shell-ink">
                              {item.description}
                            </span>
                          ) : null}
                        </span>
                      </div>
                    }
                    labelElement={
                      <span className="flex items-center gap-2">
                        {item.score != null ? (
                          <span className="text-[10px] text-shell-ink">NTI {Math.round(item.score)}</span>
                        ) : null}
                        {item.risk ? (
                          <span className={`text-[10px] font-semibold uppercase ${riskToColor(item.risk)}`}>
                            {item.risk}
                          </span>
                        ) : item.kicker ? (
                          <span className="text-[10px] uppercase tracking-[0.14em] text-shell-ink">
                            {item.kicker}
                          </span>
                        ) : null}
                      </span>
                    }
                  />
                );
              })}
            </Menu>
          )}
        </div>
      </div>
    </Dialog>
  );
}

/** Trigger button â€” place in top nav to show palette */
export function CommandPaletteTrigger() {
  return (
    <Button
      type="button"
      onClick={() => {
        window.dispatchEvent(
          new KeyboardEvent("keydown", { key: "k", ctrlKey: true, bubbles: true })
        );
      }}
      title="Open command palette (Ctrl+K / Cmd+K)"
      minimal
      icon="search"
      text={
        <span className="flex items-center gap-2">
          <span>Search</span>
          <kbd className="rounded border border-shell-border/60 bg-shell-panel/90 px-1 py-0.5 text-[9px] text-shell-ink">
            K
          </kbd>
        </span>
      }
    />
  );
}

