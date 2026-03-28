"use client";

import { useEffect, useRef, useState } from "react";
import * as d3 from "d3";
import { useRouter } from "next/navigation";

type GraphNode = {
  id: string;
  label: string;
  type: string;
  risk?: string;
};

type GraphEdge = {
  id: string;
  source: string;
  target: string;
  relationship?: string;
};

type GraphData = {
  nodes?: GraphNode[];
  edges?: GraphEdge[];
  summary?: { nodes?: number; edges?: number };
};

type SimNode = d3.SimulationNodeDatum & GraphNode;

type SimLink = d3.SimulationLinkDatum<SimNode> & {
  id: string;
  relationship?: string;
};

const TYPE_CONFIG: Record<string, { fill: string; stroke: string; r: number; label: string }> = {
  narrative:       { fill: "rgba(212,212,212,0.12)", stroke: "#d4d4d4", r: 28, label: "Narrative" },
  actor:           { fill: "rgba(180,180,180,0.10)", stroke: "#a0a0a0", r: 20, label: "Actor" },
  political_actor: { fill: "rgba(150,150,150,0.10)", stroke: "#787878", r: 20, label: "Political" },
  risk_factor:     { fill: "rgba(227,23,10,0.15)",   stroke: "#e3170a", r: 16, label: "Risk Factor" },
};
const FALLBACK = { fill: "rgba(120,120,120,0.10)", stroke: "#555555", r: 16, label: "Node" };

function truncate(s: string, max = 12) {
  return s.length > max ? s.slice(0, max - 1) + "â€¦" : s;
}

const W = 540;
const H = 340;

export function NarrativeGraph({ graph }: { graph: GraphData }) {
  const router = useRouter();
  const simRef = useRef<d3.Simulation<SimNode, SimLink> | null>(null);

  const [positions, setPositions] = useState<Record<string, { x: number; y: number }>>({});
  const [hovered, setHovered] = useState<string | null>(null);
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const [activeTypes, setActiveTypes] = useState<Set<string>>(
    new Set([...Object.keys(TYPE_CONFIG), ...(graph?.nodes?.map((n) => n.type) ?? [])])
  );

  const rawNodes = graph?.nodes ?? [];
  const rawEdges = graph?.edges ?? [];
  const allTypes = [...new Set(rawNodes.map((n) => n.type))];

  const visibleNodes = rawNodes.filter((n) => activeTypes.has(n.type));
  const visibleNodeIds = new Set(visibleNodes.map((n) => n.id));
  const visibleEdges = rawEdges.filter(
    (e) => visibleNodeIds.has(e.source) && visibleNodeIds.has(e.target)
  );

  const activeTypesKey = [...activeTypes].sort().join(",");

  useEffect(() => {
    if (visibleNodes.length === 0) return;

    const simNodes: SimNode[] = visibleNodes.map((n) => ({ ...n }));
    const nodeById = new Map(simNodes.map((n) => [n.id, n]));

    const simLinks: SimLink[] = visibleEdges
      .flatMap((e) => {
        const src = nodeById.get(e.source);
        const tgt = nodeById.get(e.target);
        if (!src || !tgt) return [];
        const link: SimLink = { id: e.id, source: src, target: tgt, relationship: e.relationship };
        return [link];
      });

    if (simRef.current) simRef.current.stop();

    const sim = d3
      .forceSimulation<SimNode>(simNodes)
      .force(
        "link",
        d3
          .forceLink<SimNode, SimLink>(simLinks)
          .id((d) => d.id)
          .distance(100)
          .strength(0.6)
      )
      .force("charge", d3.forceManyBody<SimNode>().strength(-220))
      .force("center", d3.forceCenter(W / 2, H / 2))
      .force(
        "collision",
        d3.forceCollide<SimNode>((d) => (TYPE_CONFIG[d.type]?.r ?? 16) + 14)
      )
      .alphaDecay(0.025);

    simRef.current = sim;

    sim.on("tick", () => {
      const pos: Record<string, { x: number; y: number }> = {};
      for (const n of simNodes) {
        pos[n.id] = {
          x: Math.max(44, Math.min(W - 44, n.x ?? W / 2)),
          y: Math.max(44, Math.min(H - 44, n.y ?? H / 2)),
        };
      }
      setPositions((prev) => ({ ...prev, ...pos }));
    });

    return () => { sim.stop(); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visibleNodes.length, visibleEdges.length, activeTypesKey]);

  if (rawNodes.length === 0) {
    return (
      <div className="flex h-52 items-center justify-center rounded-2xl border border-shell-border/60 bg-shell-panel/90">
        <p className="text-xs text-shell-muted/60">No graph data yet. Run the investigation pipeline.</p>
      </div>
    );
  }

  return (
    <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 overflow-hidden">
      {/* Filter bar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-shell-border/60 px-4 py-2">
        <span className="text-[10px] uppercase tracking-[0.14em] text-shell-muted/50 shrink-0">
          Filter
        </span>
        {allTypes.map((type) => {
          const cfg = TYPE_CONFIG[type] ?? FALLBACK;
          const active = activeTypes.has(type);
          return (
            <button
              key={type}
              type="button"
              onClick={() =>
                setActiveTypes((prev) => {
                  const next = new Set(prev);
                  if (next.has(type)) next.delete(type);
                  else next.add(type);
                  return next;
                })
              }
              className={`flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10px] transition-all ${
                active
                  ? "border-shell-border/80 bg-shell-panel/80 text-shell-ink"
                  : "border-shell-border/25 bg-transparent text-shell-muted/30"
              }`}
            >
              <span
                className="inline-block h-2 w-2 rounded-full"
                style={{ background: active ? cfg.stroke : "#333" }}
              />
              {cfg.label}
            </button>
          );
        })}
        <span className="ml-auto text-[10px] text-shell-muted/30 shrink-0">
          {visibleNodes.length}n Â· {visibleEdges.length}e
        </span>
      </div>

      {/* Graph canvas */}
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full"
        style={{ maxHeight: "300px" }}
        aria-label="Narrative entity graph â€” force directed"
      >
        <defs>
          <marker
            id="nos-arrow"
            markerWidth="6"
            markerHeight="6"
            refX="5"
            refY="3"
            orient="auto"
          >
            <path d="M0,0 L0,6 L6,3 z" fill="rgba(148,163,184,0.22)" />
          </marker>
        </defs>

        {/* Edges */}
        {visibleEdges.map((edge) => {
          const src = positions[edge.source];
          const tgt = positions[edge.target];
          if (!src || !tgt) return null;
          const isHov =
            hoveredEdge === edge.id ||
            hovered === edge.source ||
            hovered === edge.target;

          return (
            <g key={edge.id}>
              <line
                x1={src.x}
                y1={src.y}
                x2={tgt.x}
                y2={tgt.y}
                stroke={isHov ? "rgba(148,163,184,0.5)" : "rgba(148,163,184,0.14)"}
                strokeWidth={isHov ? 1.5 : 1}
                markerEnd="url(#nos-arrow)"
                onMouseEnter={() => setHoveredEdge(edge.id)}
                onMouseLeave={() => setHoveredEdge(null)}
                style={{ cursor: "crosshair" }}
              />
              {isHov && edge.relationship && (
                <text
                  x={(src.x + tgt.x) / 2}
                  y={(src.y + tgt.y) / 2 - 7}
                  textAnchor="middle"
                  fontSize={6}
                  fill="rgba(212,212,212,0.65)"
                  style={{ pointerEvents: "none", userSelect: "none" }}
                >
                  {edge.relationship.replace(/_/g, " ")}
                </text>
              )}
            </g>
          );
        })}

        {/* Nodes */}
        {visibleNodes.map((node) => {
          const pos = positions[node.id];
          if (!pos) return null;
          const cfg = TYPE_CONFIG[node.type] ?? FALLBACK;
          const r = cfg.r;
          const isHov = hovered === node.id;
          const isNavigable =
            node.type === "narrative" ||
            node.type === "actor" ||
            node.type === "political_actor";

          return (
            <g
              key={node.id}
              transform={`translate(${pos.x},${pos.y})`}
              onMouseEnter={() => setHovered(node.id)}
              onMouseLeave={() => setHovered(null)}
              onClick={() => {
                if (!isNavigable) return;
                if (node.type === "narrative") {
                  router.push(`/narratives/${node.id}/investigate`);
                } else {
                  router.push(`/actors/${node.id}`);
                }
              }}
              style={{ cursor: isNavigable ? "pointer" : "default" }}
            >
              {isHov && (
                <circle
                  r={r + 9}
                  fill="rgba(212,212,212,0.04)"
                  stroke="rgba(212,212,212,0.10)"
                  strokeWidth={1}
                  style={{ pointerEvents: "none" }}
                />
              )}
              <circle
                r={isHov ? r + 2 : r}
                fill={cfg.fill}
                stroke={cfg.stroke}
                strokeWidth={isHov ? 2 : 1}
              />
              <text
                textAnchor="middle"
                dominantBaseline="central"
                fontSize={r > 22 ? 8.5 : 7}
                fill={isHov ? "#eff6fb" : "#98afc6"}
                style={{ userSelect: "none", pointerEvents: "none" }}
              >
                {truncate(node.label, r > 22 ? 14 : 10)}
              </text>
              <text
                textAnchor="middle"
                y={r + 11}
                fontSize={5.5}
                fill="rgba(148,163,184,0.38)"
                style={{ userSelect: "none", pointerEvents: "none" }}
              >
                {node.type.replace(/_/g, " ").toUpperCase()}
              </text>
            </g>
          );
        })}
      </svg>

      {/* Status strip */}
      <div className="border-t border-shell-border/60 px-4 py-2 min-h-[32px]">
        {hovered ? (
          (() => {
            const n = visibleNodes.find((nd) => nd.id === hovered);
            const conns = visibleEdges.filter(
              (e) => e.source === hovered || e.target === hovered
            );
            return (
              <p className="text-[10px] text-shell-muted">
                <span className="font-semibold text-shell-ink">{n?.label}</span>
                {n?.type && (
                  <span className="ml-2 uppercase text-shell-muted/60">
                    {n.type.replace(/_/g, " ")}
                  </span>
                )}
                {conns.length > 0 && (
                  <span className="ml-2">
                    â€” {conns.length} connection{conns.length !== 1 ? "s" : ""}
                  </span>
                )}
                <span className="ml-3 text-shell-muted/40">click to navigate</span>
              </p>
            );
          })()
        ) : hoveredEdge ? (
          (() => {
            const e = visibleEdges.find((ed) => ed.id === hoveredEdge);
            return (
              <p className="text-[10px] text-shell-muted">
                Relationship:{" "}
                <span className="text-shell-ink">
                  {e?.relationship?.replace(/_/g, " ") ?? "relates to"}
                </span>
              </p>
            );
          })()
        ) : (
          <p className="text-[10px] text-shell-muted/40">
            Force-directed Â· hover nodes and edges Â· click actors / narratives to navigate
          </p>
        )}
      </div>
    </div>
  );
}
