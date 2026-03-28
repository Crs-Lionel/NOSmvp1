# Control Plane and Federation Architecture

**Version:** 1.0
**Status:** Current
**Applies to:** Schema v49, Phase 5A/5B/5C (complete)

---

## Overview

Narrative OS includes a distributed control plane and a governed federation layer that together enable sovereign fleet management and multi-node intelligence sharing. These components allow multiple NOS instances to operate independently while coordinating on software lifecycle, policy distribution, and threat intelligence signals — without compromising content isolation or trust boundaries.

The system is designed around three principles:

1. **Sovereignty first.** Each node controls its own data and policy. No hub can force a node to act; it can only issue advisory operations that the node executes locally.
2. **Trust is earned, not assumed.** Every inter-node communication is authenticated with X.509 certificates and signed with PKCS1v15/SHA-256. Unsigned traffic is downgraded to the lowest trust tier; compromised nodes are hard-blocked.
3. **Raw content never crosses boundaries.** Signal exchange between federated nodes carries only scores, metadata, and identifiers — never raw text, HTML, or article bodies.

---

## Control Plane

### Topology

The control plane uses a hub-and-spoke topology:

```
              ┌─────────────────────┐
              │    Authority Hub     │
              │  (trust tier 0)      │
              └────────┬────────────┘
                       │
          ┌────────────┼────────────┐
          │            │            │
    ┌─────┴────┐ ┌─────┴────┐ ┌────┴─────┐
    │ Regional │ │ Regional │ │ Regional │
    │   Hub    │ │   Hub    │ │   Hub    │
    └────┬─────┘ └──────────┘ └──────────┘
         │
    ┌────┴─────┐
    │   Leaf   │  ← air-gap nodes talk only to their regional hub
    │   Node   │
    └──────────┘
```

A node determines its own role at startup: if `HUB_URL` is absent, the node is a hub. If `HUB_URL` is set, the node is a leaf that registers with and heartbeats to the named hub.

### Node Identity

Every node generates an X.509 self-signed RSA-2048 certificate on first start. The node's permanent identifier is:

```
node_id = SHA-256(public_key_DER)   # hex-encoded, 64 chars
```

The certificate is stored in the `node_certificates` table and in a local PEM file. Auto-rotation occurs 30 days before certificate expiry; the node re-registers after rotation to distribute the new certificate fingerprint.

### Authentication Protocol

All hub-bound requests from a node carry three HTTP headers:

| Header | Content |
|---|---|
| `X-NOS-Node-Id` | The sender's `node_id` |
| `X-NOS-Timestamp` | ISO 8601 UTC timestamp |
| `X-NOS-Signature` | Base64url-encoded PKCS1v15/SHA-256 signature over `node_id\|timestamp\|body_sha256` |

The hub verifies:
1. Timestamp is within ±5 minutes of server time (replay protection).
2. Node is not in the compromised-node blocklist (trust tier -1).
3. Certificate fingerprint in the registry matches the claimed `node_id`.
4. Signature is valid under the stored public key.

A node that presents no signature is not rejected outright — it is classified as `TIER_UNTRUSTED` (tier 3) and may only perform read-only operations, subject to policy evaluation.

### Telemetry Collection

Each heartbeat carries three layers of telemetry:

| Layer | Fields |
|---|---|
| **System** | `cpu_pct`, `mem_mb`, `uptime_seconds` |
| **Service health** | `api_healthy`, `worker_healthy`, `db_healthy` (live probes) |
| **Pipeline health** | `queue_depth`, `pipeline_error_rate`, `pipeline_latency_ms` |
| **Policy metrics** | `policy_denials`, `policy_overrides`, `policy_anomalies` |

Telemetry is stored in `telemetry_snapshots`. The hub surfaces fleet health via `GET /api/v1/control/status`.

### Upgrade / Rollback State Machine

Software lifecycle operations move through a strict state machine:

```
pending ──► running ──► success
               │
               ├──► failed
               │
cancelled ◄───┘ (only from pending or running)
```

Invalid transitions raise `ValueError`. A node polls `GET /api/v1/control/operations/pending?node_id=<id>` to discover work. It then reports execution state back via `PATCH /api/v1/control/operations/{op_id}/status`. On successful completion, the hub updates `deployment_registry.nos_version` for the node.

### Key Storage Components

| Table | Purpose |
|---|---|
| `deployment_registry` | Fleet node registry — one row per node, trust tier, version, last heartbeat |
| `node_certificates` | Node cert PEM and fingerprint — used to verify auth headers |
| `telemetry_snapshots` | Time-series telemetry per node (all three layers) |
| `upgrade_operations` | Operation state machine rows (pending/running/success/failed/cancelled) |
| `policy_node_state` | Per-node policy acknowledgment state — tracks `assigned_policy_id` vs `acknowledged_policy_id` |

---

## Policy Runtime

### Engine

The policy engine evaluates access control and deployment decisions against five policy types:

| Policy Type | Purpose |
|---|---|
| `rbac` | Role-based access control (5 roles, cumulative permissions) |
| `tenant_isolation` | Multi-tenant data boundary enforcement |
| `deployment_gate` | Four-eyes approval for deployment operations |
| `data_lineage` | Lineage chain integrity and provenance checks |
| `federation` | Signal eligibility and trust tier gate |

For each evaluation, the engine tries the OPA sidecar first (if `OPA_URL` is set). If OPA is unavailable or the URL is absent, the Python fallback evaluators handle the decision. This makes the engine air-gap compatible without code changes.

### OPA Integration

When `OPA_URL` is configured, policy evaluation POSTs to:

```
POST {OPA_URL}/v1/data/nos/{policy_type}/allow
Content-Type: application/json

{"input": { ...policy input payload... }}
```

The result is `{"result": true}` or `{"result": false}`. The engine wraps this in a `PolicyDecision` object and logs it.

### Policy Versioning

Policies are append-only. Each `push_policy_version()` call:
1. Validates semantic version (`vX.Y.Z` format).
2. Rejects duplicate semver with different content (hash collision detection).
3. Accepts idempotent re-push of the same content (same hash = no-op).
4. Stores parsed major/minor/patch integers for efficient range queries.

`activate_policy_version()` writes a pointer in `policy_assignments`. `get_active_policy()` returns the active version for the given `policy_type` + `environment`, with fallback to `environment="all"`.

### Policy Distribution and Drift Detection

When a new policy version is activated, `policy_node_state` is updated with `assigned_policy_id` per node. Nodes acknowledge receipt via `POST /api/v1/control/policy/ack`. The drift report at `GET /api/v1/admin/policy/drift` returns all nodes where `assigned_policy_id != acknowledged_policy_id`.

### Audit Chain Integrity

All policy decisions are recorded in `policy_audit_log` with SHA-256 hash chaining:

```
chain_hash[0] = SHA-256("NOS:audit:genesis:v1")
chain_hash[N] = SHA-256(chain_hash[N-1] + "|" + fingerprint[N])
```

`fingerprint[N]` is a deterministic SHA-256 of the immutable fields of the row (policy_type, decision, node_id, subject, resource, timestamp). Any modification to a historical record breaks the chain from that point forward. The chain is verified via `GET /api/v1/admin/audit/verify-chain?table=policy_audit_log`. The same scheme applies to `audit_events`.

---

## Federation Layer

### Trust Tiers

Every peer in the federation has an assigned trust tier:

| Tier | Name | Capabilities |
|---|---|---|
| 0 | AUTHORITY | Hub authority — full bidirectional signal exchange |
| 1 | TRUSTED | Full bidirectional signal exchange |
| 2 | OBSERVER | Can receive signals; cannot publish |
| 3 | UNTRUSTED | No signal exchange; informational only |
| -1 | COMPROMISED | Hard-blocked — all communication rejected |

Trust tier changes are applied immediately. Setting a peer to tier -1 blocks all future interactions regardless of the operation being attempted.

### Handshake Protocol

Federation between two nodes is established via a two-round certificate exchange:

**Round 1 — Initiation:**
```
POST /api/v1/federation/handshake/receive  (to target)
Body: { node_id, cert_pem, nos_version, capabilities }
Headers: X-NOS-Node-Id, X-NOS-Timestamp, X-NOS-Signature
```

**Round 2 — Response:**
```
200 OK
Body: { node_id, cert_pem, nos_version, capabilities, accepted: true }
```

Both sides:
1. Verify `SHA-256(cert_pem.public_key_DER) == claimed node_id`.
2. Register the peer in `federation_peers` (status = active).
3. Record the handshake to `federation_handshakes` (immutable audit log).

Active federation is initiated locally via `POST /api/v1/federation/handshake/initiate` with a target peer URL.

### Signal Exchange

Federated signals carry intelligence metadata only — never raw content:

**Permitted signal types:** `nti_score`, `actor_risk`, `narrative_fingerprint`, `campaign_attribution`, `cib_detection`

**Forbidden fields** (rejected with 400 at both send and receive):
`content`, `raw_content`, `text`, `body`, `html`, `article`, `full_text`

The trust gate at `federation_trust.py` is the single choke-point for all signal operations. It enforces tier eligibility, publish permission (OBSERVER cannot publish), receive permission, signal type whitelist, per-peer `allowed_signal_types`, and content restriction.

### Conflict Resolution

When a federation signal conflicts with local intelligence data, the doctrine-defined resolution rules apply:

| Signal Type | Resolution Rule | Tiebreak |
|---|---|---|
| `nti_score` | Higher score wins | Higher confidence |
| `actor_risk` | More recent assessment wins | Higher confidence |
| `narrative_fingerprint` | Higher confidence wins | Higher score |
| All others | Local data wins | — |

Every resolution result includes a `rule` field naming the doctrine rule applied, for auditability.

### Topology

`GET /api/v1/federation/topology` returns the node's role (hub vs. leaf), all known peers grouped by trust tier, and recent signal activity. The endpoint is degraded-mode safe — it never raises an exception, returning a partial result if the registry is unavailable.

### Key Storage Components

| Table | Purpose |
|---|---|
| `federation_peers` | Peer registry — lifecycle, cert, trust tier, allowed signal types, activity timestamps |
| `federation_handshakes` | Immutable handshake audit log |
| `federation_signals_log` | Immutable signal exchange log — scores and metadata only, never raw content |

---

## API Reference Summary

### Control Plane

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/control/register` | Node self-registration with cert |
| POST | `/api/v1/control/heartbeat` | Signed telemetry heartbeat |
| GET | `/api/v1/control/status` | Fleet registry and node health |
| POST | `/api/v1/control/upgrade` | Issue upgrade operation to node |
| POST | `/api/v1/control/rollback` | Issue rollback operation to node |
| GET | `/api/v1/control/upgrade-history/{node_id}` | Node upgrade history |
| GET | `/api/v1/control/operations/pending` | Node polls for pending operations |
| PATCH | `/api/v1/control/operations/{op_id}/status` | Node reports operation state |
| GET | `/api/v1/control/operations/{op_id}` | Operation detail |
| POST | `/api/v1/control/policy/ack` | Node acknowledges policy receipt |

### Policy Runtime

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/admin/policy/push` | Push new policy version |
| GET | `/api/v1/admin/policy/active` | Get active policy for type+env |
| GET | `/api/v1/admin/policy/versions` | List all policy versions |
| GET | `/api/v1/admin/policy/audit` | Policy decision audit log |
| GET | `/api/v1/admin/policy/drift` | Nodes with unacknowledged policy |
| GET | `/api/v1/admin/audit/verify-chain` | Verify audit hash chain integrity |
| POST | `/api/v1/admin/audit/backfill-chain` | Backfill chain hashes (maintenance) |

### Federation

| Method | Path | Description |
|---|---|---|
| POST | `/api/v1/federation/handshake/receive` | Receive inbound handshake |
| POST | `/api/v1/federation/handshake/initiate` | Initiate outbound handshake |
| GET | `/api/v1/federation/peers` | List active peers |
| PATCH | `/api/v1/federation/peers/{node_id}/trust` | Update peer trust tier |
| POST | `/api/v1/federation/signal` | Receive inbound signal |
| GET | `/api/v1/federation/topology` | Local topology summary |
| GET | `/api/v1/federation/signals/log` | Signal exchange audit log |

---

## Relevant Files

| File | Role |
|---|---|
| `app/services/node_identity.py` | X.509 cert generation, rotation, sign/verify |
| `app/services/node_auth.py` | Auth header production and verification |
| `app/services/control_plane_client.py` | Heartbeat daemon, self-registration, telemetry |
| `app/services/policy_engine.py` | OPA + Python fallback policy evaluation |
| `app/services/audit_chain.py` | SHA-256 hash chaining, chain verification |
| `app/services/federation_handshake.py` | Two-round cert exchange protocol |
| `app/services/federation_trust.py` | Trust gate choke-point for all signal ops |
| `app/services/federation_conflict.py` | Doctrine-defined conflict resolution |
| `app/services/federation_topology.py` | Node role and peer topology summary |
| `app/services/federation_agent.py` | Signal publish/receive with trust enforcement |
| `app/storage/deployment_registry.py` | Fleet node registry |
| `app/storage/operation_repository.py` | Upgrade/rollback state machine |
| `app/storage/policy_repository.py` | Append-only policy versioning |
| `app/storage/federation_registry.py` | Peer lifecycle and signal log |

---

## Environment Variables

| Variable | Purpose |
|---|---|
| `HUB_URL` | Upstream hub URL. Absent = this node is the hub. |
| `NOS_VERSION` | Version string reported in control plane heartbeats |
| `NOS_NODE_NAME` | Human-readable node name shown in fleet registry |
| `NOS_HEARTBEAT_INTERVAL` | Seconds between heartbeats (default: 60) |
| `OPA_URL` | OPA sidecar URL (e.g. `http://localhost:8181`). Absent = Python fallback. |
| `NOS_FEDERATION_ENDPOINT` | This node's reachable URL for federation handshakes |
| `FEDERATION_ENDPOINT` | Peer NOS URL for legacy opt-in HMAC signal push |
| `FEDERATION_SECRET` | Shared HMAC secret for legacy federation signal signing |
| `FEDERATION_INSTANCE_ID` | Unique instance identifier for legacy federation config |

---

## Schema Migrations

| Migration | Tables Created / Modified |
|---|---|
| `0045` | `deployment_registry`, `node_certificates`, `telemetry_snapshots`, `upgrade_operations` |
| `0046` | `policy_versions`, `policy_assignments`, `policy_audit_log` |
| `0047` | Adds 9 telemetry columns to `telemetry_snapshots`; adds operation lifecycle columns to `upgrade_operations`; creates `policy_node_state` |
| `0048` | Adds `chain_hash` to `policy_audit_log` and `audit_events` |
| `0049` | `federation_peers`, `federation_handshakes`, `federation_signals_log` |
