"use client";

import { useState } from "react";
import { federationClient } from "@/lib/clients";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { HeroChip, PageHero } from "@/components/ui/page-hero";
import { STALE } from "@/lib/query-client";
import type {
  FederationHandshakeRequest,
  FederationPeer,
  FederationSignalLogPayload,
  FederationTopologyPayload,
  FederationTrustUpdateRequest,
} from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";

const TIER_CONFIG: Record<
  number,
  { label: string; tone: "success" | "warn" | "neutral" | "danger" }
> = {
  0: { label: "AUTHORITY", tone: "success" },
  1: { label: "TRUSTED", tone: "success" },
  2: { label: "OBSERVER", tone: "neutral" },
  3: { label: "UNTRUSTED", tone: "warn" },
  [-1]: { label: "COMPROMISED", tone: "danger" },
};

function tierConfig(tier?: number) {
  if (tier == null) return { label: "UNKNOWN", tone: "neutral" as const };
  return TIER_CONFIG[tier] ?? { label: `TIER ${tier}`, tone: "neutral" as const };
}

function statusTone(status?: string): "success" | "warn" | "danger" | "neutral" {
  const s = status?.toLowerCase();
  if (s === "online" || s === "active") return "success";
  if (s === "offline" || s === "failed") return "danger";
  if (s === "degraded") return "warn";
  return "neutral";
}

function timeSince(ts?: string) {
  if (!ts) return "-";
  const diff = Date.now() - new Date(ts).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function HandshakeModal({ onClose }: { onClose: () => void }) {
  const [endpoint, setEndpoint] = useState("");
  const initiate = useApiActionFn<unknown, FederationHandshakeRequest>(
    federationClient.initiateHandshake,
    [["federation", "topology"]],
    { success: "Handshake initiated.", error: "Handshake failed." }
  );

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!endpoint.trim()) return;
    initiate.mutate({ endpoint: endpoint.trim() });
    if (!initiate.isPending) onClose();
  }

  return (
    <div
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/50 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="mx-4 w-full max-w-md rounded-3xl border border-shell-border/60 bg-shell-panel p-6 shadow-chrome"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 className="text-sm font-semibold text-shell-ink">Initiate Handshake</h3>
        <p className="mt-1 text-xs text-shell-muted">
          Enter the peer node endpoint URL to initiate a federated handshake. The peer must be
          running Narrative OS and reachable at this address.
        </p>
        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          <input
            type="url"
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            placeholder="https://peer.nos.example.com"
            className="w-full rounded-xl border border-shell-border/60 bg-shell-bg px-3 py-2.5 text-sm text-shell-ink outline-none placeholder:text-shell-muted/50 focus:border-shell-accent/30"
          />
          <div className="flex gap-3">
            <button
              type="submit"
              disabled={!endpoint.trim() || initiate.isPending}
              className="flex-1 rounded-xl border border-shell-accent/20 bg-shell-accent/10 px-4 py-2 text-sm text-shell-accent transition-colors hover:bg-shell-accent/20 disabled:opacity-40"
            >
              {initiate.isPending ? "Initiating..." : "Initiate"}
            </button>
            <button
              type="button"
              onClick={onClose}
              className="flex-1 rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2 text-sm text-shell-muted transition-colors hover:bg-shell-elevated/80"
            >
              Cancel
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

function PeerRow({ peer }: { peer: FederationPeer }) {
  const tier = tierConfig(peer.trust_tier);
  const [expanded, setExpanded] = useState(false);

  const promote = useApiActionFn<unknown, FederationTrustUpdateRequest>(
    (body) => federationClient.updatePeerTrust(peer.node_id, body),
    [["federation", "topology"]],
    { success: "Trust tier updated." }
  );

  return (
    <>
      <tr
        className="cursor-pointer border-t border-shell-border/25 transition-colors hover:bg-shell-panel/95"
        onClick={() => setExpanded((v) => !v)}
      >
        <td className="px-4 py-3">
          <p className="font-mono text-xs text-shell-ink">{peer.node_id.slice(0, 16)}...</p>
          {peer.node_name && <p className="mt-0.5 text-[11px] text-shell-muted">{peer.node_name}</p>}
        </td>
        <td className="px-4 py-3">
          <StatusBadge label={tier.label} tone={tier.tone} />
        </td>
        <td className="px-4 py-3">
          <StatusBadge label={peer.status ?? "unknown"} tone={statusTone(peer.status)} />
        </td>
        <td className="px-4 py-3 text-right text-xs text-shell-muted">{timeSince(peer.last_handshake)}</td>
        <td className="px-4 py-3 text-right text-xs text-shell-muted">
          {(peer.signals_received ?? 0) + (peer.signals_sent ?? 0)}
        </td>
        <td className="px-4 py-3 text-right">
          <span className="text-xs text-shell-muted/40">{expanded ? "Hide" : "Open"}</span>
        </td>
      </tr>

      {expanded && (
        <tr className="border-t border-shell-border/25 bg-shell-panel/95">
          <td colSpan={6} className="px-6 py-4">
            <div className="grid grid-cols-2 gap-4 text-xs md:grid-cols-4">
              <div>
                <p className="text-[10px] uppercase tracking-[0.14em] text-shell-muted/60">Node ID</p>
                <p className="mt-1 break-all font-mono text-shell-ink">{peer.node_id}</p>
              </div>
              <div>
                <p className="text-[10px] uppercase tracking-[0.14em] text-shell-muted/60">Environment</p>
                <p className="mt-1 text-shell-ink">{peer.environment ?? "-"}</p>
              </div>
              <div>
                <p className="text-[10px] uppercase tracking-[0.14em] text-shell-muted/60">Signals In / Out</p>
                <p className="mt-1 text-shell-ink">
                  {peer.signals_received ?? 0} / {peer.signals_sent ?? 0}
                </p>
              </div>
              <div>
                <p className="text-[10px] uppercase tracking-[0.14em] text-shell-muted/60">Endpoint</p>
                <p className="mt-1 truncate text-shell-muted">{peer.endpoint ?? "-"}</p>
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  promote.mutate({ trust_tier: Math.max(-1, (peer.trust_tier ?? 3) - 1) });
                }}
                className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-1.5 text-xs text-shell-muted hover:bg-shell-elevated/80"
              >
                Promote Tier
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  promote.mutate({ trust_tier: Math.min(3, (peer.trust_tier ?? 0) + 1) });
                }}
                className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-1.5 text-xs text-shell-muted hover:bg-shell-elevated/80"
              >
                Demote Tier
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  if (confirm("Block this peer? Trust tier will be set to COMPROMISED (-1).")) {
                    promote.mutate({ trust_tier: -1 });
                  }
                }}
                className="rounded-xl border border-nos-red/20 bg-nos-red/5 px-3 py-1.5 text-xs text-nos-red hover:bg-nos-red/10"
              >
                Revoke
              </button>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

export default function FederationPage() {
  const [showHandshake, setShowHandshake] = useState(false);

  const topoQuery = useClientQuery<FederationTopologyPayload>(
    ["federation", "topology"],
    () => federationClient.getTopology(),
    { staleTime: STALE.slow }
  );

  const logQuery = useClientQuery<FederationSignalLogPayload>(
    ["federation", "signal-log"],
    () => federationClient.getSignalLog(20),
    { staleTime: STALE.slow }
  );

  if (topoQuery.isLoading) return <LoadingState label="Loading federation state..." />;
  if (topoQuery.error) {
    return <ErrorState message="Federation data unavailable - ensure the control plane is configured." />;
  }

  const topo = topoQuery.data ?? {};
  const peers = topo.peers ?? [];
  const summary = topo.summary ?? {};
  const compromisedPeers = peers.filter((p) => p.trust_tier === -1);
  const signalLog = logQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Sovereign Network"
        title="Federation Operations"
        description="Manage trust tiers, peer connectivity, and signal exchange posture across connected Narrative OS nodes."
        aside={
          <div className="grid gap-2 sm:grid-cols-3">
            <HeroChip label="Peers" value={String(summary.total_peers ?? peers.length)} />
            <HeroChip
              label="Trusted"
              value={String(summary.trusted_peers ?? peers.filter((p) => (p.trust_tier ?? 3) <= 1).length)}
              tone="success"
            />
            <HeroChip
              label="Compromised"
              value={String(summary.compromised_peers ?? compromisedPeers.length)}
              tone="danger"
            />
          </div>
        }
      />

      {compromisedPeers.length > 0 && (
        <div className="flex items-center gap-3 rounded-2xl border border-nos-red/30 bg-nos-red/10 px-5 py-3">
          <span className="text-base text-nos-red">!</span>
          <div>
            <p className="text-sm font-semibold text-nos-red">
              {compromisedPeers.length} compromised peer
              {compromisedPeers.length !== 1 ? "s" : ""} detected
            </p>
            <p className="mt-0.5 text-xs text-nos-red/70">
              All communication with these nodes is hard-blocked. Review and investigate
              immediately.
            </p>
          </div>
        </div>
      )}

      <SectionCard title="This Node" kicker="Sovereignty">
        <div className="grid gap-4 md:grid-cols-4">
          <MetricCard label="Node ID" value={topo.node_id ? `${topo.node_id.slice(0, 12)}...` : "-"} />
          <MetricCard label="Deployment Mode" value={topo.deployment_mode ?? topo.environment ?? "on-prem"} />
          <MetricCard
            label="Cert Fingerprint"
            value={topo.cert_fingerprint ? `...${topo.cert_fingerprint.slice(-8)}` : "-"}
          />
          <MetricCard label="Signals Today" value={summary.signals_exchanged_today ?? 0} />
        </div>
      </SectionCard>

      <div className="grid gap-4 md:grid-cols-4">
        <MetricCard label="Total Peers" value={summary.total_peers ?? peers.length} />
        <MetricCard
          label="Trusted"
          value={summary.trusted_peers ?? peers.filter((p) => (p.trust_tier ?? 3) <= 1).length}
        />
        <MetricCard label="Observers" value={peers.filter((p) => p.trust_tier === 2).length} />
        <MetricCard
          label="Compromised"
          value={summary.compromised_peers ?? compromisedPeers.length}
          detail={compromisedPeers.length > 0 ? "ALERT" : undefined}
        />
      </div>

      <SectionCard
        title="Connected Peers"
        kicker="Federation Network"
        aside={
          <button
            type="button"
            onClick={() => setShowHandshake(true)}
            className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-1.5 text-xs text-shell-muted transition-colors hover:bg-shell-elevated/80"
          >
            + Initiate Handshake
          </button>
        }
      >
        {peers.length === 0 ? (
          <div className="py-8 text-center">
            <p className="text-sm text-shell-muted/60">No federation peers registered.</p>
            <p className="mt-2 text-xs text-shell-muted/40">
              Use "Initiate Handshake" to connect to another Narrative OS node.
            </p>
          </div>
        ) : (
          <div className="-mx-1 overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-[10px] uppercase tracking-[0.14em] text-shell-muted/50">
                  <th className="px-4 pb-2 font-normal">Node</th>
                  <th className="px-4 pb-2 font-normal">Trust Tier</th>
                  <th className="px-4 pb-2 font-normal">Status</th>
                  <th className="px-4 pb-2 font-normal text-right">Last Handshake</th>
                  <th className="px-4 pb-2 font-normal text-right">Signals</th>
                  <th className="px-4 pb-2 font-normal" />
                </tr>
              </thead>
              <tbody>
                {peers.map((peer) => (
                  <PeerRow key={peer.node_id} peer={peer} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <SectionCard title="Signal Exchange Log" kicker="Audit">
        {signalLog.length === 0 ? (
          <p className="text-xs text-shell-muted/60">No signal exchanges recorded yet.</p>
        ) : (
          <div className="space-y-2">
            {signalLog.slice(0, 15).map((entry, i) => {
              const tier = tierConfig(entry.trust_tier);
              return (
                <div
                  key={entry.id ?? i}
                  className="flex items-center gap-3 rounded-xl border border-shell-border/40 bg-shell-panel/95 px-3 py-2 text-xs"
                >
                  <span className="shrink-0 text-shell-muted/50">
                    {entry.direction === "in" ? "IN" : "OUT"}
                  </span>
                  <span className="shrink-0 font-mono text-shell-muted/60">
                    {entry.peer_node_id?.slice(0, 12)}...
                  </span>
                  <span className="text-shell-ink">{entry.signal_type ?? "signal"}</span>
                  <StatusBadge label={tier.label} tone={tier.tone} />
                  <span className="ml-auto shrink-0 text-shell-muted/40">{timeSince(entry.timestamp)}</span>
                </div>
              );
            })}
            {(logQuery.data?.total ?? 0) > 15 && (
              <p className="pt-1 text-center text-xs text-shell-muted/40">
                +{(logQuery.data?.total ?? 0) - 15} more exchanges in audit log
              </p>
            )}
          </div>
        )}
      </SectionCard>

      <SectionCard title="Trust Tier Reference" kicker="Federation Doctrine">
        <div className="grid gap-3 md:grid-cols-5">
          {Object.entries(TIER_CONFIG).map(([tier, cfg]) => (
            <div key={tier} className="rounded-xl border border-shell-border/40 bg-shell-panel/95 px-3 py-3">
              <StatusBadge label={cfg.label} tone={cfg.tone} />
              <p className="mt-2 text-[10px] text-shell-muted/60">
                {tier === "0" && "Full authority. Hub node. Bidirectional signal exchange."}
                {tier === "1" && "Fully trusted. Bidirectional signal exchange."}
                {tier === "2" && "Observer. Receive signals only. Cannot publish."}
                {tier === "3" && "Untrusted. Informational only. No signal exchange."}
                {tier === "-1" && "Hard-blocked. All communication rejected."}
              </p>
            </div>
          ))}
        </div>
      </SectionCard>

      {showHandshake && <HandshakeModal onClose={() => setShowHandshake(false)} />}
    </div>
  );
}
