# Narrative OS — Architecture Diagram Pack

Full set of 15 architecture diagrams. All diagrams use Mermaid syntax and render in VS Code (Markdown Preview), GitHub, GitLab, Notion, and Obsidian.

Produced in the recommended order: executive overview → operational flow → component depth → governance and topology → operations and roadmap.

---

## Contents

1. [High-Level System Architecture](#diagram-1--high-level-system-architecture)
2. [End-to-End Mission Flow](#diagram-2--end-to-end-mission-flow)
3. [Source Ingestion Architecture](#diagram-3--source-ingestion-architecture)
4. [Data Processing and Intelligence Pipeline](#diagram-4--data-processing-and-intelligence-pipeline)
5. [Anti-Narrative Generation Workflow](#diagram-5--anti-narrative-generation-workflow)
6. [Response Deployment and Measurement Workflow](#diagram-6--response-deployment-and-measurement-workflow)
7. [Canonical Data Model / ERD](#diagram-7--canonical-data-model--erd)
8. [Approval, Policy, and Governance Flow](#diagram-8--approval-policy-and-governance-flow)
9. [Deployment Topology](#diagram-9--deployment-topology)
10. [Security and Trust Boundary Architecture](#diagram-10--security-and-trust-boundary-architecture)
11. [Control Plane and Federation Topology](#diagram-11--control-plane-and-federation-topology)
12. [Analyst + AI Operational Swimlane](#diagram-12--analyst--ai-operational-swimlane)
13. [Narrative Lifecycle State Machine](#diagram-13--narrative-lifecycle-state-machine)
14. [Observability and Operations Architecture](#diagram-14--observability-and-operations-architecture)
15. [Capability Roadmap and Maturity Map](#diagram-15--capability-roadmap-and-maturity-map)

---

## Diagram 1 — High-Level System Architecture

**Audience:** founders, leadership, investors, enterprise customers, senior engineers
**What it shows:** full platform at executive level — all five functional layers and cross-cutting platform services in one view

```mermaid
graph LR
    SRC["External Sources\nRSS · Social · Messaging\nVideo · Web · Dark Web\nAnalyst Upload"]

    subgraph ING["① Ingestion"]
        COL["25+ Collectors"]
        SREG["Source Registry\n+ Reliability"]
        LIN["Lineage Stamp\n+ Entity Extraction"]
    end

    subgraph PROC["② Processing & Intelligence"]
        WRK["Worker Pool\nclean · dedup · embed"]
        CLU["Narrative Clustering\n+ Labeling"]
        NTI["NTI Scoring\n6-signal index 0–100"]
        CIB["CIB Detection"]
        ACT["Actor & Campaign\nDetection + Graph"]
        ONT["Ontology\n9 types · 14 relations"]
        MEM["Lifecycle · Memory\nPropagation · Velocity"]
    end

    subgraph GEN["③ Generation"]
        BRF["Intelligence Brief"]
        RSP["Response Generator"]
        CNT["7-Format Content\ntext · thread · article\nimage · audio · video"]
    end

    subgraph GOV["④ Governance"]
        APQ["Approval Queue\nFour-Eyes Gate"]
        POL["Policy Engine\nOPA + Python Fallback"]
        AUT["RBAC + Tenant\nIsolation"]
        ACH["Audit Chain\nSHA-256 Hash-Chained"]
    end

    subgraph DEPL["⑤ Deployment & Measure"]
        ENG["Deployment Engine\nIdempotent · Retry"]
        CHA["Channel Adapters\nwebhook · social · email"]
        ROI["ROI · A/B · NTI Delta\nMTTD · MTTR · Attribution"]
    end

    subgraph CROSS["Platform Services — Cross-Cutting"]
        API["REST API + Dashboard\n80+ endpoints · JWT · RBAC"]
        OBS["Prometheus · Grafana\nLoki · Jaeger · SMTP"]
        CP["Control Plane\nHub · Heartbeat · Fleet\nUpgrade · Policy Distribution"]
        FED["Federation Layer\nTrust-Tiered Peers\nCert Auth · Conflict Doctrine"]
    end

    SRC --> COL
    COL --> SREG --> LIN
    LIN --> WRK
    WRK --> CLU --> NTI
    WRK --> CIB
    WRK --> ACT
    NTI --> ONT
    NTI --> MEM
    NTI --> BRF
    BRF --> RSP --> CNT --> APQ
    APQ --> POL --> AUT
    AUT --> ENG
    ENG --> CHA
    CHA --> ROI
    ROI -->|"learning loop"| RSP

    API -.->|"queries"| NTI
    API -.->|"governs"| APQ
    API -.->|"controls"| ENG
    OBS -.->|"monitors"| WRK
    OBS -.->|"monitors"| ENG
    CP -.->|"fleet ops"| COL
    FED <-->|"metadata signals only"| CLU
    ACH -.->|"chains all decisions"| APQ
```

---

## Diagram 2 — End-to-End Mission Flow

**Audience:** product teams, solution architects, onboarding engineers, customers
**What it shows:** full operational loop from hostile signal detection through measured response, with approval and learning feedback

```mermaid
flowchart LR
    A(["① SENSE\nMonitor 25+ sources\nfor hostile signal"])
    B(["② NORMALIZE\nExtract · Deduplicate\nStamp lineage"])
    C(["③ INFER\nCluster · Label\nScore NTI"])
    D{NTI ≥\nthreshold?}
    E(["Watch & Update\nNarrative Memory"])
    F(["④ GENERATE\nProduce brief\nCreate 7-format assets"])
    G(["⑤ APPROVE\nAnalyst review\nPolicy gate · Four-eyes"])
    H{Analyst\ndecision?}
    I(["⑥ DEPLOY\nRoute to channels\nIdempotent publish\nAudit record"])
    J(["⑦ MEASURE\nEngagement · NTI delta\nROI · A/B outcome"])
    K(["⑧ LEARN\nUpdate effectiveness\nFeed signal back"])

    A --> B --> C --> D
    D -- No --> E
    E -->|"velocity spike"| C
    D -- Yes --> F --> G --> H
    H -- Reject --> F
    H -- Approve --> I --> J --> K
    K -->|"optimise generation"| F
    K -->|"recalibrate scoring"| C
```

---

## Diagram 3 — Source Ingestion Architecture

**Audience:** ingestion engineers, platform engineers, compliance reviewers
**What it shows:** full collection fabric — source diversity, adapter pattern, concurrency control, lineage stamping, and error handling

```mermaid
graph TD
    subgraph OPEN["Open Web & News"]
        R1["RSS · GDELT · Guardian\nMediaStack · GNews\nFinanceNews · Wikidata"]
        R2["Wayback · CommonCrawl\nWikipedia Events"]
    end

    subgraph SOC["Social & Messaging"]
        R3["Twitter/X · Bluesky\nMastodon · Nitter"]
        R4["Reddit · HackerNews\n4chan · Pastebin"]
        R5["Telegram · TikTok\nInstagram · YouTube"]
    end

    subgraph ALT["Alternative & Dark"]
        R6["Dark Web · Onion\nSnscrape · Ytdlp"]
    end

    subgraph ANA["Analyst-Fed"]
        R7["Manual Upload\nWebhook Ingest"]
    end

    subgraph ADAPT["Collector Adapters"]
        CA["CollectorBase\n+ per-source adapter\n(rate limits · retry · auth\nbatch size · polite delays)"]
    end

    subgraph CTRL["Collection Control"]
        SR["Source Registry\nenabled / disabled\ncredentials · config"]
        CL["Collector Loader\ndynamic discovery\nsources.yaml driven"]
        WP["Adaptive Worker Pool\nconcurrency · backpressure\nper-source scheduling"]
    end

    subgraph ENRICH["Post-Collect Enrichment"]
        LIN["Lineage Stamp\nsource · url · hash\ntimestamp · collector"]
        EE["Entity Extraction\npersons · orgs · locations\nthreat actors · crypto"]
        REL["Source Reliability\nupdate per-run score\nhistorical EMA"]
    end

    subgraph STORE["Output"]
        RH["Run History\nper-collector telemetry\nduration · events · status"]
        DL["Dead Letter\nfailed events\nreplay queue"]
        EV["Canonical Events\nnormalized storage\nready for processing"]
    end

    OPEN & SOC & ALT & ANA --> CA
    CA --> SR --> CL --> WP
    WP --> LIN --> EE --> REL --> EV
    WP -->|"on failure"| DL
    WP --> RH
```

---

## Diagram 4 — Data Processing and Intelligence Pipeline

**Audience:** AI engineers, backend engineers, architects, analysts
**What it shows:** full raw-to-intelligence transform chain, including all worker stages, scoring, detection, ontology writing, and output products

```mermaid
graph LR
    EV(["Normalized Events"])

    subgraph CLEAN["Stage 1 — Clean"]
        W1["Text Cleaner\nHTML strip · noise remove\nlanguage normalize"]
        W2["Deduplicator\ncontent hash + semantic merge\ncross-source"]
    end

    subgraph EMBED["Stage 2 — Embed"]
        W3["Embedding Service\nall-MiniLM-L6-v2\n384-dim vectors"]
        W4["Language Detector\nper-event locale"]
    end

    subgraph CLUSTER["Stage 3 — Cluster & Label"]
        W5["Narrative Clusterer\ncosine similarity\nthreshold-based grouping"]
        W6["Narrative Labeler\nLLM-assisted label\ntaxonomy classification"]
        W7["Keyword Filter\nconfigured taxonomy match"]
    end

    subgraph SCORE["Stage 4 — Score & Detect"]
        W8["NTI Scorer\n6 signals: velocity · spread\ncoord · novelty · source · sentiment\n→ composite 0–100"]
        W9["CIB Detector\ncross-platform sync matrix\ncosine similarity threshold"]
        W10["Actor Detector\nplatform identity resolution\nbio + behaviour cluster"]
        W11["Campaign Tracker\nactor → narrative attribution\ntimeline binding"]
    end

    subgraph ENRICH["Stage 5 — Enrich & Model"]
        W12["Narrative Memory\npersist cluster state\nmerge returning clusters"]
        W13["Lifecycle Engine\nemerging → peak → dormant"]
        W14["Propagation & Velocity\nspread rate · node reach\ncross-platform timing"]
        W15["Fingerprint\nhash identity for dedup\nmutation detection anchor"]
        W16["Mutation Detector\nsemantic drift vs origin\nclaim divergence scoring"]
    end

    subgraph ONT["Stage 6 — Ontology"]
        W17["Ontology Writer\nNarrative · Actor · Location\nCampaign · Platform · Event\nPsychVector · Content nodes\nSPREADS_ON · INFLUENCES\nTRIGGERS · TARGETED_ACTOR\n+ 10 more relation types"]
        W18["Entity Resolution\nembedding cosine dedup\ncross-source identity merge"]
    end

    subgraph OUT["Outputs"]
        O1["Intelligence Storage\nnarratives · scores · briefs"]
        O2["Semantic Search API\nhybrid cosine + BM25 text"]
        O3["Analyst Brief\nPDF · structured export"]
    end

    EV --> W1 --> W2
    W2 --> W3 --> W4
    W4 --> W5 --> W6
    W4 --> W7
    W6 --> W8
    W6 --> W9 --> W10 --> W11
    W8 --> W12 --> W13 --> W14
    W8 --> W15
    W8 --> W16
    W13 --> W17 --> W18
    W11 --> W17
    W18 --> O1 --> O2
    O1 --> O3
```

---

## Diagram 5 — Anti-Narrative Generation Workflow

**Audience:** AI engineers, product teams, operations teams, leadership
**What it shows:** multi-format asset factory from intelligence brief through quality-scored, analyst-ready response variants

```mermaid
flowchart TD
    BRF(["Intelligence Brief\nnarrative summary · NTI score\nactor list · recommended tone"])

    BRF --> COST["Cost-Aware Provider Selection\nOpenRouter · Ollama · Stub\nmodel routing by format + budget"]

    COST --> RSP["Response Generator\ncounter-frame strategy\nmessaging + platform targeting"]

    RSP --> FORMAT{Format\nBranch}

    FORMAT --> T1["Text Response\nshort-form counter-claim"]
    FORMAT --> T2["Thread\nmulti-post rebuttal sequence"]
    FORMAT --> T3["Article\nlong-form counter-narrative"]
    FORMAT --> T4["WhatsApp\nsharing-optimised message"]
    FORMAT --> T5["Image Brief\nvisual narrative prompt"]
    FORMAT --> T6["Audio Script\nspoken counter-narrative"]
    FORMAT --> T7["Video Script\nshort-form video brief"]

    T5 --> IMG["Image Service\nDALL-E / Stable Diffusion\n→ rendered image asset"]
    T6 --> AUD["Audio Service\nTTS synthesis\n→ audio file"]

    T1 & T2 & T3 & T4 & IMG & AUD & T7 --> SCORE

    SCORE["Quality Scorer\nrelevance · tone · safety\nranking across variants"]

    SCORE --> AB["A/B Variant Tagging\noptional framing variants\nfor effectiveness testing"]
    AB --> REG["Asset Registry\ndurable storage\ncontent hash · format · metadata"]
    REG --> APQ(["→ Approval Queue\nDiagram 8"])
```

---

## Diagram 6 — Response Deployment and Measurement Workflow

**Audience:** operations teams, architects, solution engineers, leadership
**What it shows:** approved asset release, channel routing, idempotency controls, error paths, and the measurement feedback loop

```mermaid
flowchart LR
    APQ(["Approved Asset\nformat · channel · content_id"])

    APQ --> GATE["Release Gate\ndeployment policy check\nfour-eyes confirmation"]

    GATE --> ENG["Deployment Engine\nidempotency check\nbefore-publish dedup"]

    ENG --> ROUTE{Channel\nRouter}

    ROUTE --> C1["Webhook\nHTTP POST · signed · retry"]
    ROUTE --> C2["Twitter/X API\noAuth2 · thread-aware"]
    ROUTE --> C3["Telegram Bot API\nchannel post"]
    ROUTE --> C4["WhatsApp Business API\ntemplate message"]
    ROUTE --> C5["Reddit API\nsubreddit post · reply"]
    ROUTE --> C6["Email / SMTP\nalert routing"]
    ROUTE --> C7["Logfile / Audit\noffline + air-gap mode"]

    C1 & C2 & C3 & C4 & C5 & C6 & C7 --> RESULT

    RESULT{Deploy\nResult?}
    RESULT -- Success --> REC["Deployment Record\noperation · timestamp\nchannel · content_id\nwritten to audit chain"]
    RESULT -- Transient Fail --> RETRY["Retry\nExponential Backoff"]
    RETRY --> ENG
    RESULT -- Permanent Fail --> DL["Dead Letter Queue"]

    REC --> M1["Engagement Metrics\nreach · clicks · shares"]
    REC --> M2["NTI Delta\nscore before vs after"]
    REC --> M3["ROI Calculator\ncost-per-reach · MTTD · MTTR"]
    REC --> M4["A/B Outcome\nvariant winner selection"]
    REC --> M5["Attribution\ncausal vs organic"]

    M1 & M2 & M3 & M4 & M5 -->|"learning signal"| OPT(["Optimization Loop\n→ Generation Diagram 5"])
```

---

## Diagram 7 — Canonical Data Model / ERD

**Audience:** backend engineers, DB engineers, architects, auditors
**What it shows:** core data entities, relationships, multi-tenant boundaries, and audit/lineage concepts

```mermaid
erDiagram
    TENANTS {
        string tenant_id PK
        string name
        string plan
        datetime created_at
    }

    NARRATIVE_EVENTS {
        int id PK
        string tenant_id FK
        string source
        string source_url
        string title
        string language
        string lineage_id FK
        datetime collected_at
    }

    NARRATIVES {
        int id PK
        string tenant_id FK
        string label
        string taxonomy
        float nti_score
        string lifecycle_stage
        int cluster_id
        datetime first_seen
        datetime last_seen
    }

    ACTORS {
        int id PK
        string platform
        string handle
        float risk_score
        string tier
        datetime first_seen
    }

    CAMPAIGNS {
        int id PK
        string name
        string tenant_id FK
        string actor_id FK
        datetime detected_at
        string status
    }

    GENERATED_RESPONSES {
        int id PK
        int narrative_id FK
        string tenant_id FK
        string format
        string status
        string content_hash
        string model_used
        float quality_score
        datetime created_at
    }

    DEPLOYMENTS {
        int id PK
        int response_id FK
        string channel
        string status
        string idempotency_key
        datetime deployed_at
    }

    LINEAGE_RECORDS {
        int id PK
        string source_url
        string collector
        string content_hash
        datetime collected_at
    }

    POLICY_AUDIT_LOG {
        int id PK
        string policy_type
        string decision
        string subject
        string resource
        string node_id
        string chain_hash
        datetime recorded_at
    }

    RUN_HISTORY {
        int id PK
        string collector
        int events_collected
        string status
        string error
        datetime run_at
    }

    TENANTS ||--o{ NARRATIVE_EVENTS : "owns"
    TENANTS ||--o{ NARRATIVES : "owns"
    TENANTS ||--o{ CAMPAIGNS : "owns"
    TENANTS ||--o{ GENERATED_RESPONSES : "owns"
    NARRATIVE_EVENTS }o--|| LINEAGE_RECORDS : "traced by"
    NARRATIVE_EVENTS }o--o{ NARRATIVES : "clusters into"
    NARRATIVES ||--o{ GENERATED_RESPONSES : "triggers"
    GENERATED_RESPONSES ||--o{ DEPLOYMENTS : "deployed via"
    ACTORS ||--o{ CAMPAIGNS : "attributed to"
    NARRATIVES }o--o{ ACTORS : "driven by"
```

---

## Diagram 8 — Approval, Policy, and Governance Flow

**Audience:** governance teams, security teams, enterprise customers, architects
**What it shows:** how human approval and machine policy jointly control all deployment actions, with tamper-evident audit throughout

```mermaid
flowchart TD
    GEN(["Generated Content Asset\nformat · narrative_id · quality_score"])

    GEN --> APQ["Approval Queue\npriority by NTI score\npending state"]

    APQ --> NOTIFY["Notify Analyst\nAPI alert · dashboard flag"]

    NOTIFY --> REVIEW{Analyst\nReview}

    REVIEW -- "Auto-approve\nhigh NTI + trusted template" --> GATE
    REVIEW -- Approve --> GATE
    REVIEW -- Reject --> REJ["Rejected\nfeedback logged\nreturned to generator"]

    GATE["Policy Engine\nOPA sidecar OR Python fallback"]

    GATE --> P1["RBAC\nrole has deploy permission?"]
    GATE --> P2["Tenant Isolation\ncontent within tenant boundary?"]
    GATE --> P3["Deployment Gate\nfour-eyes: second approver present?"]
    GATE --> P4["Data Lineage\nprovenance chain intact?"]
    GATE --> P5["Federation Gate\ntrust tier eligible for channel?"]

    P1 & P2 & P3 & P4 & P5 --> DECISION{All Checks\nPass?}

    DECISION -- Yes --> ALLOW["ALLOW\nPass to Deployment Engine"]
    DECISION -- No --> DENY["DENY\nBlocked — reason logged"]

    ALLOW --> AUDT
    DENY --> AUDT
    REJ --> AUDT

    AUDT["Audit Chain\nSHA-256 hash-chained record\nimmutable · tamper-evident\nverifiable by chain endpoint"]

    ALLOW --> DEPLOY(["→ Deployment Engine\nDiagram 6"])
```

---

## Diagram 9 — Deployment Topology

**Audience:** DevOps, platform teams, customers, solution architects
**What it shows:** all five deployment modes and key infrastructure differences between them

```mermaid
graph TD
    subgraph SAAS["SaaS / Cloud"]
        SA1["API · Workers · Dashboard"]
        SA2["PostgreSQL — managed RDS"]
        SA3["Redis Queue — ElastiCache"]
        SA4["OpenRouter LLM"]
        SA5["Docker Compose / ECS"]
    end

    subgraph VPC["VPC / Private Cloud"]
        VP1["API · Workers · Dashboard"]
        VP2["PostgreSQL — customer-managed"]
        VP3["Redis Queue"]
        VP4["OpenRouter or internal LLM"]
        VP5["Helm / Kubernetes — customer VPC"]
    end

    subgraph ONPREM["On-Premises"]
        OP1["API · Workers · Dashboard"]
        OP2["PostgreSQL — on-prem server"]
        OP3["Redis Queue"]
        OP4["Ollama — local GPU/CPU LLM"]
        OP5["k3s + Helm — installer script"]
    end

    subgraph AIRGAP["Air-Gap"]
        AG1["API · Workers · Dashboard"]
        AG2["PostgreSQL — local"]
        AG3["Redis Queue — local"]
        AG4["Ollama — no outbound network"]
        AG5["docker-compose airgap profile"]
    end

    subgraph EDGE["Edge"]
        EG1["API · Workers (lightweight)"]
        EG2["SQLite — embedded"]
        EG3["In-process queue — no Redis"]
        EG4["Ollama — small model"]
        EG5["docker-compose edge profile"]
    end

    HUB(["Control Plane Hub\nFleet Registry · Policy Distributor"])

    SAAS -.->|"signed heartbeat"| HUB
    VPC -.->|"signed heartbeat"| HUB
    ONPREM -.->|"signed heartbeat"| HUB
    AIRGAP -.->|"via regional hub only"| HUB
    EDGE -.->|"optional heartbeat"| HUB
```

---

## Diagram 10 — Security and Trust Boundary Architecture

**Audience:** security reviewers, enterprise customers, architects, compliance teams
**What it shows:** trust zones, auth controls, secrets handling, tenant isolation, and all external boundary crossings

```mermaid
graph LR
    subgraph EXT["External Zone"]
        U1["Analysts + Operators\nJWT auth"]
        U2["Admin Users\nJWT + TOTP MFA"]
        U3["External Data Sources\n25+ platforms · outbound only"]
        U4["LLM Providers\nOpenRouter · Ollama\nHTTPS · API key"]
        U5["Deployment Channels\nwebhook · social · email\nHTTPS · signed POST"]
        U6["Federated NOS Peers\nX.509 cert auth\nmetadata signals only"]
    end

    subgraph APIZ["API Boundary"]
        GW["API Gateway\nJWT Auth · Rate Limiter\nCORS · Input Validation\nFastAPI"]
        TOTP2["TOTP / MFA\nDashboard Login"]
    end

    subgraph INTZ["Internal Platform Trust Zone"]
        RBAC2["RBAC Service\n5 roles · cumulative permissions"]
        TEN["Tenant Context\nisolation enforced per request"]
        POL2["Policy Engine\nOPA sidecar · Python fallback"]
        SEC["Secrets Provider\nenv · Vault · k8s secrets"]
        WRK2["Workers\ningestion · processing · deployment"]
        CP2["Control Plane Client\nsigned heartbeat · node cert auth"]
        FED2["Federation Agent\ncert-based trust · no raw content"]
    end

    subgraph DATAZ["Storage Zone"]
        DB["Database\nPostgres / SQLite\ntenant-keyed rows"]
        AUDIT2["Audit Chain\nSHA-256 chained\nimmutable log"]
        SECSTORE["Secret Store\nenv / Vault / k8s"]
    end

    U1 -->|"JWT"| GW
    U2 -->|"JWT + TOTP"| TOTP2
    TOTP2 --> GW
    U3 -->|"collector outbound only"| WRK2
    U4 -->|"HTTPS · API key"| WRK2
    U5 -->|"HTTPS · signed"| WRK2
    U6 <-->|"X.509 cert headers\nmetadata only"| FED2

    GW --> RBAC2 --> TEN --> POL2
    POL2 --> WRK2
    SEC --> SECSTORE
    CP2 -->|"signed headers"| INTZ

    WRK2 --> DB
    DB --> AUDIT2
    SECSTORE -.->|"inject at runtime"| INTZ
```

---

## Diagram 11 — Control Plane and Federation Topology

**Audience:** chief architects, platform teams, security teams, enterprise buyers
**What it shows:** hub-and-spoke fleet management, certificate-based node identity, operation state machine, and federation trust tier model

```mermaid
graph TD
    subgraph HUBZ["Authority Hub  —  Trust Tier 0"]
        HUB["Authority Hub Node\nnode_id = SHA-256(pubkey_DER)\nFleet Registry\nPolicy Distributor\nUpgrade Orchestrator\nFederation Authority"]
    end

    subgraph REGZ["Regional Hubs  —  Trust Tier 1"]
        RHA["Regional Hub A\nForwards ops to leaves\nAggregates telemetry\nProxy policy distribution"]
        RHB["Regional Hub B"]
    end

    subgraph LEAFZ["Leaf Nodes"]
        L1["Leaf — SaaS\nregisters · heartbeats\npolls pending ops\nreports op status"]
        L2["Leaf — VPC"]
        L3["Leaf — On-Prem\n(via Regional Hub A)"]
        L4["Leaf — Air-Gap\nregional hub only\nno direct hub access"]
    end

    subgraph FEDZ["Federation Peers"]
        FP1["Trusted Peer  Tier 1\nFull bidirectional signals\nnti_score · actor_risk\nnarrative_fingerprint\ncampaign_attribution\ncib_detection"]
        FP2["Observer Peer  Tier 2\nReceive-only\nCannot publish"]
        FP3["Untrusted Peer  Tier 3\nNo signal exchange\nInformational only"]
        FP4["Compromised  Tier -1\nHard-blocked\nAll traffic rejected"]
    end

    HUB -->|"① X.509 signed register\n② heartbeat + telemetry\n③ policy assignment\n④ upgrade/rollback ops"| RHA
    HUB -->|"same protocol"| RHB
    HUB -->|"direct"| L1
    HUB -->|"direct"| L2
    RHA -->|"proxied ops"| L3
    RHA -->|"proxied ops"| L4

    HUB <-->|"Two-round cert handshake\nSHA-256 fingerprint verify\nMetadata signals only"| FP1
    HUB -->|"Receive-only\nno publish permitted"| FP2
    HUB -.->|"registered, no exchange"| FP3
    HUB -->|"BLOCKED — all rejected"| FP4

    L1 -.->|"poll pending ops\nreport op status"| RHA
```

---

## Diagram 12 — Analyst + AI Operational Swimlane

**Audience:** product teams, operations teams, training, customers
**What it shows:** who does what — AI platform, analyst, approver, deployment engine, and measurement system across the full mission sequence

```mermaid
sequenceDiagram
    participant SRC as Sources
    participant AI as AI Platform
    participant ANA as Analyst
    participant ADM as Approver / Admin
    participant DEP as Deployment Engine
    participant MSR as Measurement

    SRC->>AI: Publish raw signals (25+ collectors)
    AI->>AI: Normalize · Deduplicate · Embed
    AI->>AI: Cluster narratives · Score NTI
    AI->>AI: Detect CIB · Actors · Campaigns

    alt NTI below threshold
        AI->>AI: Monitor — update narrative memory
    else NTI above threshold
        AI->>AI: Generate intelligence brief
        AI->>AI: Produce response assets — 7 formats
        AI->>ANA: Notify — high-threat narrative flagged
    end

    ANA->>ANA: Review brief · NTI score · actor graph
    ANA->>ANA: Review generated response variants

    alt Analyst rejects
        ANA->>AI: Reject with feedback signal
        AI->>AI: Revise or discard asset
    else Analyst approves
        ANA->>ADM: Submit for second approval (four-eyes)
        ADM->>ADM: Policy engine — RBAC · tenant · gate

        alt Policy denied
            ADM->>ANA: Deny — policy reason logged to audit chain
        else Policy passes
            ADM->>DEP: Release approval + channel selection
            DEP->>DEP: Idempotency check
            DEP->>SRC: Publish to channel (webhook · social · email)
            DEP->>AI: Deployment record written to audit chain
        end
    end

    DEP->>MSR: Signal deployment completion
    MSR->>MSR: Collect engagement · NTI delta · ROI
    MSR->>AI: Feed effectiveness signal back
    AI->>AI: Update model · recalibrate scoring
```

---

## Diagram 13 — Narrative Lifecycle State Machine

**Audience:** engineers, analysts, product teams
**What it shows:** valid lifecycle states for a narrative and for a response asset, with all valid transitions

```mermaid
stateDiagram-v2
    [*] --> Emerging : first cluster detected

    state "Narrative Lifecycle" as NL {
        Emerging : Low spread\nFew sources\nNTI rising
        Growing : Multi-source spread\nVelocity increasing
        Peak : Maximum spread\nHighest NTI\nMost actor activity
        Declining : Spread reducing\nVelocity dropping
        Dormant : Minimal activity\nNo new events\nMemory retained

        Emerging --> Growing : velocity spike or\ncross-platform detection
        Growing --> Peak : NTI plateau or\nmax spread reached
        Peak --> Declining : engagement drops or\ncounter-narrative deployed
        Declining --> Dormant : no new events\nfor configured TTL
        Dormant --> Emerging : reactivation detected\nnew matching events
        Dormant --> [*] : TTL expired — archived
    }

    state "Response Asset Lifecycle" as RL {
        Generated : asset created\nawaiting review
        PendingApproval : in analyst queue\npriority-ordered by NTI
        Approved : analyst approved\nawaiting policy gate
        Rejected : analyst rejected\nfeedback logged
        Deployed : published to channel\naudit record written
        DeployFailed : deployment failed\ndead-letter queue

        Generated --> PendingApproval : auto-queued on creation
        PendingApproval --> Approved : analyst approves
        PendingApproval --> Rejected : analyst rejects
        Approved --> Deployed : policy passes + deploy succeeds
        Approved --> DeployFailed : policy blocks or channel error
        DeployFailed --> PendingApproval : requeue for review
        Rejected --> [*] : archived
        Deployed --> [*] : measurement begins
    }
```

---

## Diagram 14 — Observability and Operations Architecture

**Audience:** SRE, platform teams, operations leadership
**What it shows:** full observability stack — what each service emits, where it flows, and how operators consume it

```mermaid
graph LR
    subgraph APP["Application Services"]
        A1["API Service\nFastAPI"]
        A2["Ingestion Workers"]
        A3["Processing Workers"]
        A4["Deployment Engine"]
        A5["Control Plane Client\nheartbeat telemetry"]
    end

    subgraph EMIT["Telemetry Emission"]
        M1["Prometheus Metrics\n/metrics endpoint\ncpu · mem · queue depth\nrequest rate · error rate\nworker saturation · NTI trends"]
        L1["Structured Logs\nJSON · log level · trace_id\ncollector events · pipeline stages\ndeployment records"]
        T1["Distributed Traces\nOpenTelemetry spans\nrequest → worker → DB\nservice dependency graph"]
    end

    subgraph COLL["Collection & Storage"]
        PROM["Prometheus\nscrape every 15s\ntime-series retention"]
        LOKI["Loki\nlog aggregation\nlabel-indexed"]
        JAEG["Jaeger\ntrace storage\nservice map"]
    end

    subgraph VIZ["Visualisation & Alerting"]
        GRAF["Grafana\nPipeline Health\nNTI Score Trends\nDeployment Success Rate\nWorker Saturation\nFleet Telemetry"]
        ALERT["Alert Manager\nSMTP email\nthreshold-based rules\nescalation policy"]
    end

    subgraph TOOLS["Operations Tools"]
        HC["scripts/health_check.py\nDB · Redis · API · worker"]
        EX["scripts/export_metrics.py\nCSV · external sink"]
        SLA["scripts/sla_report.py\nMTTD · MTTR · uptime"]
        SA["scripts/security_audit.py\ndependency CVE scan\nweekly CI job"]
    end

    subgraph OPS["Operators"]
        SRE_U["SRE / On-Call"]
        OPS_U["Operations Lead"]
    end

    A1 & A2 & A3 & A4 & A5 --> M1
    A1 & A2 & A3 & A4 & A5 --> L1
    A1 & A3 --> T1

    M1 --> PROM
    L1 --> LOKI
    T1 --> JAEG

    PROM & LOKI & JAEG --> GRAF
    PROM --> ALERT

    ALERT -->|"email · page"| SRE_U
    GRAF --> SRE_U
    GRAF --> OPS_U
    HC & EX & SLA & SA --> OPS_U
```

---

## Diagram 15 — Capability Roadmap and Maturity Map

**Audience:** leadership, investors, product strategy, program management
**What it shows:** current maturity per capability pillar and the strategic investment tracks ahead

```mermaid
graph TD
    subgraph DONE["✅  Complete — Production-Grade  (schema v49)"]
        C1["Source Ingestion\n25+ collectors · lineage · reliability\nrun history · dead letter · entity extraction"]
        C2["Intelligence Processing\nNTI scoring · CIB · actor · campaign\nclustering · labeling · lifecycle · propagation · mutation"]
        C3["Ontology World Model\n9 node types · 14 relation types\ntemporal queries · semantic + hybrid search\nembedding entity resolution"]
        C4["Anti-Narrative Generation\n7 formats · image materialization\naudio TTS · cost-aware provider routing\nA/B variant tagging"]
        C5["Deployment & Channels\nwebhook live · multi-channel adapters\nidempotent publish · dead letter · retry"]
        C6["Measurement & ROI\nA/B testing · NTI delta · MTTD · MTTR\ncausal vs organic attribution"]
        C7["Enterprise Governance\nRBAC · multi-tenant · four-eyes approval\nOPA policy engine · SHA-256 audit chain\nTOTP MFA · rate limiting"]
        C8["Control Plane & Federation\nX.509 node identity · hub-and-spoke fleet\nupgrade state machine · policy distribution\ntrust-tiered federation · conflict doctrine\ndrift detection · chain verification"]
        C9["Observability\nPrometheus · Grafana · Loki\nJaeger · SMTP alerts · health checks\nSLA reports · security audit CI"]
        C10["Multi-Mode Deployment\nSaaS · VPC · on-prem · air-gap · edge\nDocker Compose · Helm · k8s · Terraform"]
    end

    subgraph NEXT["🔶  Next — Three Parallel Investment Tracks"]
        N1["Track A — Operational Scale\nconnection pooling · async pipeline\nmulti-region deployment playbooks\nfleet growth automation\nload test beyond current benchmark"]
        N2["Track B — Analyst UX\ninvestigation workflow UI\nnarrative drill-down · actor timeline\none-click brief export with approval\nreduced analyst time-to-response"]
        N3["Track C — Intelligence Refinement\nNTI calibration (200+ labeled narratives)\nCIB benchmark vs confirmed takedown data\nactor disambiguation F1 measurement\ncross-lingual scoring validation"]
    end

    subgraph TARGET["🎯  Target State — Enterprise Fleet Product"]
        T1["Multi-Tenant SaaS at Scale\n100+ analyst seats\nsub-10s detection-to-brief\nenterprise SLA commitments"]
        T2["Governed Intelligence Network\nN-node federated fleet\ncross-org threat sharing\npolicy-enforced signal routing"]
        T3["Defensible Accuracy Claims\nNTI calibrated ±5 pts\nCIB precision/recall published\nactor disambiguation F1 greater than 0.85"]
    end

    DONE --> NEXT
    N1 --> T1
    N2 --> T1
    N3 --> T2
    N3 --> T3
```

---

*Diagram pack v1.0 — 2026-03-22 — Narrative OS schema v49*
*All 15 diagrams use Mermaid. Render in VS Code (Markdown Preview Enhanced), GitHub, GitLab, Notion, Obsidian.*
*Color guide: blue = ingestion · green = intelligence · orange = generation · red = deployment · gray = governance · purple = federation*
