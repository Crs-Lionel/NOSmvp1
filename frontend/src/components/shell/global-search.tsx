"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Card, Divider, Icon, InputGroup, Menu, MenuItem, Spinner } from "@blueprintjs/core";
import { workspaceClient } from "@/lib/clients";
import type {
  ActorListItem,
  ActorsPayload,
  NarrativeListItem,
  NarrativesPayload,
} from "@/lib/contracts";
import { useClientQuery } from "@/lib/queries";
import { NtiScoreRing } from "@/components/ui/nti-score-ring";
import { StatusBadge } from "@/components/ui/status-badge";

type SearchResult =
  | { kind: "narrative"; item: NarrativeListItem }
  | { kind: "actor"; item: ActorListItem };

function ntiScore(item: NarrativeListItem) {
  const score = item.nti?.composite_score ?? item.nti?.confidence ?? item.confidence;
  const normalized = typeof score === "number" ? score : typeof score === "string" ? parseFloat(score) : NaN;
  return Number.isNaN(normalized) ? null : normalized;
}

function actorRiskTone(score?: number): "danger" | "warn" | "neutral" {
  if (score == null) return "neutral";
  if (score >= 0.75) return "danger";
  if (score >= 0.5) return "warn";
  return "neutral";
}

function actorRiskLabel(score?: number): string {
  if (score == null) return "UNKNOWN";
  if (score >= 0.75) return "CRITICAL";
  if (score >= 0.5) return "HIGH";
  if (score >= 0.25) return "MEDIUM";
  return "LOW";
}

function highlight(text: string, query: string) {
  if (!query.trim()) return text;
  const index = text.toLowerCase().indexOf(query.toLowerCase());
  if (index === -1) return text;
  return (
    <>
      {text.slice(0, index)}
      <mark className="rounded bg-shell-accent/30 text-shell-ink">{text.slice(index, index + query.length)}</mark>
      {text.slice(index + query.length)}
    </>
  );
}

export function GlobalSearch() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [selectedIdx, setSelectedIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const { data: narrativeData } = useClientQuery<NarrativesPayload>(
    ["ui", "narratives", "ALL"],
    () => workspaceClient.getNarratives(60)
  );
  const { data: actorData } = useClientQuery<ActorsPayload>(
    ["actors", "ALL", "risk_score"],
    () => workspaceClient.getActors(60, "risk_score")
  );

  const q = query.toLowerCase();

  const filteredNarratives: SearchResult[] = useMemo(
    () =>
      (narrativeData?.narratives ?? [])
        .filter((narrative) => narrative.title.toLowerCase().includes(q))
        .map((item) => ({ kind: "narrative" as const, item })),
    [narrativeData, q]
  );

  const filteredActors: SearchResult[] = useMemo(
    () =>
      (actorData?.actors ?? [])
        .filter((actor) => (actor.label || actor.id).toLowerCase().includes(q))
        .map((item) => ({ kind: "actor" as const, item })),
    [actorData, q]
  );

  const results: SearchResult[] = useMemo(
    () =>
      query.trim()
        ? [...filteredNarratives.slice(0, 5), ...filteredActors.slice(0, 3)]
        : [
            ...(narrativeData?.narratives ?? []).slice(0, 5).map((item) => ({
              kind: "narrative" as const,
              item,
            })),
            ...(actorData?.actors ?? []).slice(0, 3).map((item) => ({
              kind: "actor" as const,
              item,
            })),
          ],
    [actorData?.actors, filteredActors, filteredNarratives, narrativeData?.narratives, query]
  );

  const navigate = useCallback(
    (result: SearchResult) => {
      setOpen(false);
      setQuery("");
      if (result.kind === "narrative") {
        router.push(`/narratives/${result.item.id}/investigate`);
      } else {
        router.push(`/actors/${encodeURIComponent(result.item.id)}`);
      }
    },
    [router]
  );

  useEffect(() => {
    setSelectedIdx(0);
  }, [query]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === "ArrowDown" && open) {
        event.preventDefault();
        setSelectedIdx((index) => Math.min(index + 1, results.length - 1));
      } else if (event.key === "ArrowUp" && open) {
        event.preventDefault();
        setSelectedIdx((index) => Math.max(index - 1, 0));
      } else if (event.key === "Enter" && open && results[selectedIdx]) {
        navigate(results[selectedIdx]);
      } else if (event.key === "Escape") {
        setOpen(false);
        setQuery("");
      }
    };

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [navigate, open, results, selectedIdx]);

  useEffect(() => {
    const handler = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  useEffect(() => {
    if (open) {
      setSelectedIdx(0);
      setTimeout(() => inputRef.current?.focus(), 30);
    }
  }, [open]);

  const hasResults = results.length > 0;
  const noMatch = open && query.trim() && filteredNarratives.length === 0 && filteredActors.length === 0;

  return (
    <div ref={containerRef} className="relative w-full lg:w-[420px]">
      <InputGroup
        inputRef={inputRef}
        leftIcon="search"
        rightElement={
          <div className="flex items-center gap-2 pr-2">
            {query ? (
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  setOpen(true);
                  inputRef.current?.focus();
                }}
                className="rounded border border-shell-border/60 bg-shell-panel/90 px-1.5 py-0.5 text-[10px] text-shell-ink transition hover:bg-shell-elevated/80"
              >
                clear
              </button>
            ) : null}
            <kbd className="rounded border border-shell-border/60 bg-shell-panel/90 px-1.5 py-0.5 text-[10px] text-shell-ink">
              K
            </kbd>
          </div>
        }
        value={query}
        placeholder="Search narratives, actors..."
        className="w-full"
        onChange={(event) => {
          setQuery(event.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setSelectedIdx((index) => Math.min(index + 1, results.length - 1));
          } else if (event.key === "ArrowUp") {
            event.preventDefault();
            setSelectedIdx((index) => Math.max(index - 1, 0));
          } else if (event.key === "Enter" && results[selectedIdx]) {
            navigate(results[selectedIdx]);
          } else if (event.key === "Escape") {
            setOpen(false);
            setQuery("");
          }
        }}
      />

      {open && (hasResults || noMatch || !query.trim()) ? (
        <Card className="bp6-card absolute left-0 right-0 top-full z-50 mt-2 max-h-[440px] overflow-hidden border border-shell-border/60 bg-shell-bg p-0 shadow-2xl">
          <div className="border-b border-shell-border/60 px-4 py-2">
            <p className="text-[10px] uppercase tracking-wide text-shell-ink">
              {query.trim()
                ? `${filteredNarratives.length} narrative${filteredNarratives.length !== 1 ? "s" : ""}, ${filteredActors.length} actor${filteredActors.length !== 1 ? "s" : ""} for "${query}"`
                : `Top results â€” ${narrativeData?.total ?? 0} narratives, ${actorData?.count ?? 0} actors`}
            </p>
          </div>

          <div className="max-h-[400px] overflow-y-auto">
            {open && !hasResults && query.trim() ? (
              <div className="px-4 py-6 text-center text-sm text-shell-ink">
                No results for â€œ{query}â€
              </div>
            ) : (
              <Menu className="bp6-menu">
                {results.some((result) => result.kind === "narrative") ? (
                  <>
                    <MenuItem
                      disabled
                      text="Narratives"
                      className="border-b border-shell-border/25 uppercase tracking-[0.18em] text-shell-ink"
                    />
                    {results
                      .filter((result) => result.kind === "narrative")
                      .map((result) => {
                        const flatIdx = results.indexOf(result);
                        const item = result.item as NarrativeListItem;
                        const score = ntiScore(item);
                        const riskTone = item.risk === "CRITICAL" ? "danger" : item.risk === "HIGH" ? "warn" : "neutral";
                        return (
                          <MenuItem
                            key={`narrative-${item.id}`}
                            active={flatIdx === selectedIdx}
                            onClick={() => navigate(result)}
                            onMouseEnter={() => setSelectedIdx(flatIdx)}
                            text={
                              <div className="flex min-w-0 items-center gap-3">
                                <NtiScoreRing score={score} size="sm" />
                                <span className="min-w-0">
                                  <span className="block truncate text-sm text-shell-ink">
                                    {highlight(item.title, query)}
                                  </span>
                                </span>
                              </div>
                            }
                            labelElement={<StatusBadge label={item.risk || "LOW"} tone={riskTone} />}
                          />
                        );
                      })}
                  </>
                ) : null}

                {results.some((result) => result.kind === "actor") ? (
                  <>
                    <MenuItem
                      disabled
                      text="Actors"
                      className="border-t border-shell-border/60 border-b border-shell-border/25 uppercase tracking-[0.18em] text-shell-muted/60"
                    />
                    {results
                      .filter((result) => result.kind === "actor")
                      .map((result) => {
                        const flatIdx = results.indexOf(result);
                        const item = result.item as ActorListItem;
                        const label = item.label || item.id;
                        return (
                          <MenuItem
                            key={`actor-${item.id}`}
                            active={flatIdx === selectedIdx}
                            onClick={() => navigate(result)}
                            onMouseEnter={() => setSelectedIdx(flatIdx)}
                            text={
                              <div className="flex min-w-0 items-center gap-3">
                                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-shell-border/60 bg-shell-panel/90 text-[10px] text-shell-ink">
                                  {(item.actor_type || "?")[0].toUpperCase()}
                                </div>
                                <span className="min-w-0">
                                  <span className="block truncate text-sm text-shell-ink">
                                    {highlight(label, query)}
                                  </span>
                                  {item.actor_type ? (
                                    <span className="block text-[10px] uppercase tracking-wide text-shell-ink">
                                      {item.actor_type}
                                    </span>
                                  ) : null}
                                </span>
                              </div>
                            }
                            labelElement={
                              <StatusBadge
                                label={actorRiskLabel(item.risk_score)}
                                tone={actorRiskTone(item.risk_score)}
                              />
                            }
                          />
                        );
                      })}
                  </>
                ) : null}
              </Menu>
            )}
          </div>

          <div className="flex items-center gap-4 border-t border-shell-border/60 px-4 py-2 text-[10px] text-shell-ink">
            <span>â†‘â†“ navigate</span>
            <span>â†µ open</span>
            <span>esc close</span>
            <span className="ml-auto flex items-center gap-2">
              {query && !hasResults ? <Spinner size={12} intent="none" /> : null}
              Search bar
            </span>
          </div>
        </Card>
      ) : null}
    </div>
  );
}

