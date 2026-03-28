# Narrative OS API — Quick Start Guide

**Base URL:** `http://your-server:8000/api/v1`
**Interactive docs:** `http://your-server:8000/docs` (Swagger UI)
**OpenAPI schema:** `http://your-server:8000/openapi.json`

---

## Authentication

All endpoints require an API key passed in the request header:

```http
X-API-Key: your-api-key-here
```

**Key types:**
- **Viewer key** (`API_VIEWER_KEY`) — Read-only access: GET endpoints
- **Admin key** (`API_ADMIN_KEY`) — Full access: GET + POST + admin operations

Get your keys from your system administrator or from the `.env` file.

---

## Rate Limits

Default: **60 requests per minute** per API key. Exceeding this returns `HTTP 429 Too Many Requests`.

---

## Error Codes

| HTTP Code | Meaning |
|-----------|---------|
| 200 | Success |
| 400 | Bad request — check your request body |
| 401 | Missing or invalid API key |
| 403 | API key does not have permission for this operation |
| 404 | Resource not found |
| 422 | Validation error — check parameter types |
| 429 | Rate limit exceeded |
| 500 | Server error — check system health |

---

## 5 Essential API Flows

### Flow 1 — List Active CRITICAL Narratives

Find all narratives currently at CRITICAL threat level.

**Request:**
```bash
curl -s \
  -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/narratives?limit=10" \
  | python -m json.tool
```

**Response fields:**
```json
{
  "data": [
    {
      "id": 42,
      "label": "Water contamination conspiracy",
      "risk_level": "CRITICAL",
      "nti_score": 81.3,
      "velocity": 0.72,
      "post_count": 847,
      "top_actors": ["account_x", "channel_y"],
      "created_at": "2026-03-19T10:23:00Z"
    }
  ],
  "total": 3
}
```

**Filter by tier:**
```bash
# Only CRITICAL narratives
curl -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/narratives?risk_level=CRITICAL"
```

---

### Flow 2 — Get an Analyst Brief for a Narrative

Retrieve (or generate) the full intelligence brief for a specific narrative.

**Request:**
```bash
# Get existing brief
curl -s \
  -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/narratives/42/brief" \
  | python -m json.tool

# Force regeneration (LLM call)
curl -s \
  -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/narratives/42/brief?regenerate=true" \
  | python -m json.tool
```

**Response fields:**
```json
{
  "narrative_id": 42,
  "label": "Water contamination conspiracy",
  "executive_summary": "A coordinated disinformation campaign...",
  "threat_assessment": "CRITICAL",
  "key_actors": ["actor_a", "actor_b"],
  "spread_pattern": "Originated on Telegram, amplified on Twitter...",
  "cib_score": 0.85,
  "recommended_action": "Immediate counter-narrative deployment via Twitter and Telegram",
  "counter_narrative_angle": "Cite official water quality reports from the past 30 days",
  "generated_at": "2026-03-19T11:00:00Z"
}
```

---

### Flow 3 — Approve a Counter-Narrative in the Queue

Review and approve generated counter-narrative content for deployment.

**Step 3a — List pending content:**
```bash
curl -s \
  -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/responses/approval-queue" \
  | python -m json.tool
```

**Response:**
```json
{
  "pending": [
    {
      "id": 15,
      "narrative_id": 42,
      "format": "social_post",
      "content": "Official water quality reports confirm all tested sites within WHO safe limits for the past 30 days. The claims spreading online are false. [Source: Ministry of Health]",
      "quality_score": 0.87,
      "status": "PENDING",
      "created_at": "2026-03-19T11:05:00Z"
    }
  ]
}
```

**Step 3b — Approve the content:**
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Factually verified and tonally appropriate"}' \
  "http://localhost:8000/api/v1/responses/15/approve"
```

**Step 3c — Request an edit:**
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"edit_instructions": "Change opening sentence to cite the Health Minister by name"}' \
  "http://localhost:8000/api/v1/responses/15/request-edit"
```

**Step 3d — Reject:**
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"reason": "Off-target — does not address the core claim"}' \
  "http://localhost:8000/api/v1/responses/15/reject"
```

---

### Flow 4 — Deploy Approved Content to a Channel

Deploy all approved counter-narrative formats for a narrative to live channels.

**Request:**
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"channels": ["twitter", "telegram"]}' \
  "http://localhost:8000/api/v1/narratives/42/deploy"
```

**Response:**
```json
{
  "deployments": [
    {
      "response_id": 15,
      "channel": "twitter",
      "status": "success",
      "post_url": "https://twitter.com/...",
      "reach_estimate": 12500,
      "deployed_at": "2026-03-19T11:10:00Z"
    }
  ],
  "failed": []
}
```

**Check available channels first:**
```bash
curl -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/deployment/channels"
```

---

### Flow 5 — Get ROI Metrics for the Last 30 Days

Check whether the system is working — are threat levels dropping after deployment?

**Request:**
```bash
curl -s \
  -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/metrics/roi" \
  | python -m json.tool
```

**Response:**
```json
{
  "period_days": 30,
  "narratives_detected": 47,
  "narratives_deployed": 23,
  "effectiveness_rate": 0.74,
  "mttd_hours": 12.3,
  "mttr_hours": 28.7,
  "total_reach": 1250000,
  "nti_avg_before": 68.2,
  "nti_avg_after_24h": 51.4,
  "nti_avg_after_72h": 38.9
}
```

**Get trajectory for a specific narrative:**
```bash
curl -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/narratives/42/trajectory"
```

---

## Additional Useful Endpoints

### System Health
```bash
# Overall system health (no auth required)
curl http://localhost:8000/api/v1/health

# Worker status
curl -H "X-API-Key: $API_VIEWER_KEY" http://localhost:8000/api/v1/workers

# Dead letter queue
curl -H "X-API-Key: $API_VIEWER_KEY" http://localhost:8000/api/v1/dead-letters
```

### Actor Intelligence
```bash
# List high-risk actors
curl -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/actor-registry?min_tier=HIGH"

# Actor history
curl -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/actor-registry/actor_name/history"
```

### Narrative Feedback (NTI Calibration)
```bash
# Tell the system a score is too high
curl -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"type": "SCORE_TOO_HIGH", "analyst_note": "This is organic concern, not disinformation"}' \
  "http://localhost:8000/api/v1/narratives/42/feedback"

# Types: SCORE_TOO_HIGH | SCORE_TOO_LOW | MISCLASSIFIED | CORRECT
```

### NTI Score Details
```bash
# Current NTI scores for all narratives
curl -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/narratives/nti-scores?min_tier=HIGH"
```

### Narrative Lifecycle
```bash
# All narratives at PEAK state
curl -H "X-API-Key: $API_VIEWER_KEY" \
  "http://localhost:8000/api/v1/lifecycle/state/PEAK"
```

---

## Python Client Example

```python
import httpx

BASE_URL = "http://localhost:8000/api/v1"
API_KEY = "your-admin-key"

headers = {"X-API-Key": API_KEY}

with httpx.Client(base_url=BASE_URL, headers=headers, timeout=30) as client:
    # Get CRITICAL narratives
    narratives = client.get("/narratives", params={"risk_level": "CRITICAL"}).json()

    for n in narratives.get("data", []):
        print(f"Narrative {n['id']}: {n['label']} — NTI {n['nti_score']}")

        # Get the analyst brief
        brief = client.get(f"/narratives/{n['id']}/brief").json()
        print(f"  Recommended action: {brief.get('recommended_action')}")

        # Get pending responses
        queue = client.get("/responses/approval-queue").json()
        pending = [r for r in queue.get("pending", []) if r["narrative_id"] == n["id"]]

        for r in pending:
            print(f"  Pending {r['format']}: {r['content'][:80]}...")
            # Approve (add your own review logic here)
            client.post(f"/responses/{r['id']}/approve",
                       json={"reason": "Reviewed and approved"})
```

---

## Control Plane API (Admin only)

These endpoints manage the NOS fleet. All require the admin key plus node identity headers (`X-NOS-Node-Id`, `X-NOS-Timestamp`, `X-NOS-Signature`) on peer-to-peer calls.

### Register a node
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"node_id":"<sha256>","node_name":"hub-01","environment":"cloud","nos_version":"0.2.0"}' \
  "http://localhost:8000/api/v1/control/register"
```

### Fleet status
```bash
curl -H "X-API-Key: $API_ADMIN_KEY" \
  "http://localhost:8000/api/v1/control/status"
# Returns: { "health": { "total_nodes": 3, "healthy": 2 }, "nodes": [...] }
```

### Trigger an upgrade
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"node_id":"<id>","to_version":"0.3.0","from_version":"0.2.0"}' \
  "http://localhost:8000/api/v1/control/upgrade"
# Returns: { "operation_id": "...", "status": "pending" }
```

### Node polls for pending operations
```bash
# Called by a node on its own hub
curl -H "X-API-Key: $API_ADMIN_KEY" \
  "http://localhost:8000/api/v1/control/operations/pending?node_id=<id>"
```

### Node reports execution progress
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"node_id":"<id>","state":"success","verified_version":"0.3.0"}' \
  "http://localhost:8000/api/v1/control/operations/{operation_id}/status"
```

---

## Policy Runtime API (Admin only)

### Push a new policy version
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "policy_type": "rbac",
    "semver": "v2.0.0",
    "environment": "all",
    "content": {"permissions": {"analyst": {"narratives": ["read"]}}},
    "description": "Add analyst read permission for narratives"
  }' \
  "http://localhost:8000/api/v1/admin/policy/push"
```

### Check active policy
```bash
curl -H "X-API-Key: $API_ADMIN_KEY" \
  "http://localhost:8000/api/v1/admin/policy/active?policy_type=rbac"
```

### Policy drift report (which nodes are behind)
```bash
curl -H "X-API-Key: $API_ADMIN_KEY" \
  "http://localhost:8000/api/v1/admin/policy/drift"
# Returns nodes whose acknowledged policy != assigned version
```

### Verify audit chain integrity
```bash
curl -H "X-API-Key: $API_ADMIN_KEY" \
  "http://localhost:8000/api/v1/admin/audit/verify-chain?table=policy_audit_log"
# Returns: { "valid": true, "rows_checked": 1247, "broken_at_id": null }
```

---

## Federation API (Admin only)

Federation is opt-in. Nodes must complete a handshake before any signal exchange is permitted.

### Initiate handshake with a peer
```bash
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"peer_url": "https://peer-instance.example.com", "proposed_tier": 1}' \
  "http://localhost:8000/api/v1/federation/handshake/initiate"
```

### List federation peers
```bash
curl -H "X-API-Key: $API_ADMIN_KEY" \
  "http://localhost:8000/api/v1/federation/peers"
# Returns: peers with trust_tier, status, last_handshake_at, allowed_signal_types
```

### Set peer trust tier
```bash
# Block a compromised peer (tier -1)
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "Content-Type: application/json" \
  -d '{"trust_tier": -1}' \
  "http://localhost:8000/api/v1/federation/peers/{node_id}/trust"
```

### Receive a federated signal
```bash
# Called by a remote NOS peer — node identity headers required
# Only NTI_SCORE, ACTOR_RISK, NARRATIVE_FINGERPRINT are accepted
# Raw content is always rejected (HTTP 400)
curl -s -X POST \
  -H "X-API-Key: $API_ADMIN_KEY" \
  -H "X-NOS-Node-Id: <peer_node_id>" \
  -H "X-NOS-Timestamp: <iso-timestamp>" \
  -H "X-NOS-Signature: <base64url-sig>" \
  -H "Content-Type: application/json" \
  -d '{"signal_type":"NTI_SCORE","instance_id":"<peer_id>","narrative_id":"42","score":81.3,"confidence":0.9,"metadata":{"tier":"HIGH"}}' \
  "http://localhost:8000/api/v1/federation/signal"
```

### Federation topology
```bash
curl -H "X-API-Key: $API_ADMIN_KEY" \
  "http://localhost:8000/api/v1/federation/topology"
# Returns: local node role, all peers with tier distribution, recent signal activity
```

---

## Full Endpoint Reference

See the interactive Swagger UI at `http://your-server:8000/docs` for the complete endpoint list with request/response schemas and try-it-now functionality.

| Category | Endpoints |
|----------|-----------|
| System | `GET /health`, `GET /metrics`, `GET /workers` |
| Narratives | `GET /narratives`, `GET /narratives/{id}`, `GET /narratives/{id}/brief`, `GET /narratives/{id}/trajectory` |
| NTI | `GET /narratives/nti-scores`, `POST /narratives/{id}/feedback` |
| Lifecycle | `GET /lifecycle/state/{state}`, `GET /narratives/{id}/lifecycle` |
| Actors | `GET /actor-registry`, `GET /actor-registry/{name}/history` |
| CIB | `GET /cib/flagged`, `POST /cib/scan` |
| Responses | `GET /responses`, `GET /responses/approval-queue`, `POST /responses/{id}/approve` |
| Deployment | `GET /deployment/channels`, `POST /narratives/{id}/deploy` |
| ROI | `GET /metrics/roi`, `GET /metrics/roi/trend` |
| A/B Testing | `GET /ab-tests`, `POST /ab-tests`, `GET /ab-tests/{id}/results` |
| RBAC | `GET /rbac/roles`, `POST /rbac/assign` |
| Lineage | `GET /lineage/{type}/{id}`, `GET /lineage/trace/{trace_id}` |
| Control plane | `POST /control/register`, `POST /control/heartbeat`, `GET /control/status`, `POST /control/upgrade`, `POST /control/rollback`, `GET /control/operations/pending`, `POST /control/operations/{id}/status`, `POST /control/policy/ack` |
| Policy | `POST /admin/policy/push`, `GET /admin/policy/active`, `GET /admin/policy/versions`, `GET /admin/policy/audit`, `GET /admin/policy/drift` |
| Audit | `GET /admin/audit/verify-chain`, `POST /admin/audit/backfill-chain`, `GET /audit/export` |
| Federation | `POST /federation/handshake/receive`, `POST /federation/handshake/initiate`, `GET /federation/peers`, `POST /federation/peers/{id}/trust`, `POST /federation/signal`, `GET /federation/topology`, `GET /federation/signals/log` |
| Admin | `POST /admin/trigger`, `POST /admin/calibrate` |

---

*API version: 1.1 | Last updated: 2026-03-22*
