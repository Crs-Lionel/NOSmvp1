# Narrative OS — Analyst Guide

**For:** Communications analysts, intelligence officers, and PR professionals
**Not required:** Any engineering or technical background

---

## What Is Narrative OS?

Narrative OS is a narrative intelligence platform that does three things:

1. **IDENTIFY** — Monitors the internet continuously for narratives targeting your organisation, country, or brand. Scores each narrative by threat level in real time.

2. **MANIPULATE** — Analyses who is behind each narrative, how fast it is spreading, whether it is coordinated or organic, and what actors are driving it.

3. **DEPLOY** — Generates professional counter-narrative content in 7 formats and publishes it to your channels with your approval.

You do not write the counter-narratives. The system drafts them. You review and approve.

---

## Logging In

### Dashboard (Primary Interface)

1. Open your browser and go to the Dashboard URL provided by your administrator (default: `http://localhost:8501`)
2. If authentication is required, enter your username and password
3. The dashboard refreshes automatically every 30–60 seconds

### API Access (Advanced)

Your administrator will provide:
- An **API Viewer Key** — for reading data (GET requests)
- An **API Admin Key** — for approvals and deployments (POST requests)

Include your key in every API request:
```
X-API-Key: your-key-here
```

---

## The Dashboard — Panel by Panel

### 1. Pipeline Health (Top of Dashboard)

**What it shows:** Whether the system is running and collecting data.

| Indicator | Meaning |
|-----------|---------|
| Green "Last run: X minutes ago" | System is healthy |
| Orange "Last run: > 30 minutes ago" | Investigate — pipeline may have stalled |
| Red "No recent runs" | Alert your engineering contact immediately |

**What to do if unhealthy:** Contact your technical administrator. Reference RUNBOOK.md — F1 for the recovery procedure.

---

### 2. Top 5 Threats

**What it shows:** The five most dangerous narratives detected right now, ranked by NTI (Narrative Threat Index) score.

**Reading the table:**

| Column | What it means |
|--------|---------------|
| **Label** | A short name for the narrative cluster (e.g., "Vaccine conspiracy — rural water") |
| **NTI Score** | Threat level 0–100. 75+ = CRITICAL, 55–74 = HIGH, 35–54 = MEDIUM, 0–34 = LOW |
| **Tier** | CRITICAL / HIGH / MEDIUM / LOW in colour |
| **Velocity** | How fast this narrative is spreading (0–1 scale). > 0.5 = fast spread |
| **Posts** | Number of posts/articles detected in this cluster |
| **Top Actor** | The most active account or source driving this narrative |
| **Platform** | Primary platform where it is spreading |

**When to act:**
- **CRITICAL (75+):** Act immediately. Generate and deploy counter-narrative today.
- **HIGH (55–74):** Act within 24 hours.
- **MEDIUM (35–54):** Monitor. Prepare a response brief.
- **LOW (0–34):** Log and watch. No immediate action required.

---

### 3. NTI Score Explanation

The Narrative Threat Index combines 7 signals:

| Signal | Weight | What it measures |
|--------|--------|-----------------|
| Coordinated Inauthentic Behaviour (CIB) | 30% | Are multiple accounts posting identical content simultaneously? |
| Velocity | 25% | How fast is the narrative spreading? |
| Source Unreliability | 20% | Are the primary sources known misinformation outlets? |
| Actor Risk | 15% | Have the key actors been flagged for past CIB? |
| Platform Spread | 10% | Is this appearing on multiple platforms simultaneously? |
| Persistence Bonus | +5 pts | Has this narrative lasted > 24h without dying out? |
| Recency Decay | Multiplier | Older narratives score lower — focus on active threats |

A score of 75+ means the narrative is spreading fast, from suspicious coordinated accounts, on multiple platforms. This is the highest-urgency scenario.

---

### 4. Actor Registry

**What it shows:** The individuals, organisations, and accounts that are most active in spreading hostile narratives.

**Reading the table:**

| Column | What it means |
|--------|---------------|
| **Actor Name** | Canonical identity (multiple usernames deduplicated to one record) |
| **Risk Tier** | CRITICAL / HIGH / MEDIUM / LOW based on narrative count and CIB involvement |
| **Narratives** | How many distinct narrative clusters this actor has appeared in |
| **CIB Linked** | Yes/No — has this actor been detected as part of a coordinated campaign? |
| **Platforms** | Which platforms this actor operates on |

**What "CRITICAL" actor risk means:** This actor has appeared in many hostile narratives and has been flagged for coordinated behaviour. Treat their content as likely intentional disinformation.

---

### 5. Narrative Lifecycle

**What it shows:** The current stage of each narrative's spread.

| Stage | Meaning | Recommended Action |
|-------|---------|-------------------|
| **EMERGING** | Just appearing. Few posts, low velocity | Monitor. Prepare a response. Do not over-react. |
| **GROWING** | Accelerating spread. More sources picking it up | Escalate to HIGH priority. Brief stakeholders. |
| **PEAK** | Maximum spread. This is the most dangerous moment | Deploy counter-narrative NOW. |
| **DECLINING** | Spread slowing. Losing momentum | Evaluate if counter-narrative is working. |
| **DORMANT** | No new posts for 72 hours | Archive. Continue monitoring for reactivation. |

**Key insight:** A DECLINING narrative may REACTIVATE. If you see a narrative go from DORMANT back to EMERGING, a new actor may be relaunching the campaign.

---

### 6. Approval Queue

**What it shows:** Counter-narrative content that the system has generated and is waiting for your review.

**The approval workflow:**

```
System detects CRITICAL/HIGH narrative
          ↓
System generates counter-narrative content (7 formats)
          ↓
Content appears in Approval Queue (status: PENDING)
          ↓
You review each format
          ↓
    ┌─────────────────────────────────┐
    │  APPROVE → Content deployed     │
    │  REJECT  → Content discarded    │
    │  REQUEST EDIT → Send back for   │
    │    revision (you write what      │
    │    needs changing)              │
    └─────────────────────────────────┘
```

**The 7 content formats:**

| Format | Use case |
|--------|---------|
| `social_post` | Twitter/X post (≤ 280 chars) |
| `thread` | 5-tweet thread for more context |
| `article` | 800-word article for website or press release |
| `whatsapp` | Short message for WhatsApp/messaging apps (≤ 150 chars) |
| `image_brief` | DALL-E prompt + caption for image generation |
| `audio_script` | 60–90 second script for audio/podcast |
| `video_script` | Scene-by-scene video script |

**How to review content:**

1. Read the preview text carefully
2. Verify all factual claims are accurate — the system uses LLM-generated content and may occasionally make errors
3. Check the tone: it should be authoritative and factual, never inflammatory or emotional
4. If the content looks good: click **Approve**
5. If the content has an error: click **Request Edit** and type what needs changing
6. If the content is completely wrong or off-target: click **Reject**

**You are the last line of defence.** No content is published without your approval. Read carefully.

---

### 7. Deployment Status

**What it shows:** Which publishing channels are available and what has been recently deployed.

**Channel readiness:**

| Status | Meaning |
|--------|---------|
| **Ready (green)** | Channel is authenticated and can publish |
| **Offline (red)** | Channel credentials are missing or expired — contact your administrator |

**Reading the deployments table:**

| Column | Meaning |
|--------|---------|
| **Narrative ID** | Which narrative this counter-content was deployed against |
| **Channel** | Where it was published (twitter, telegram, whatsapp, etc.) |
| **Status** | success / failed / pending |
| **Reach** | Estimated audience size (if available from platform API) |
| **URL** | Direct link to the published post (if available) |

---

### 8. ROI Metrics

**What it shows:** Whether the system is working — is the threat level going down after you deploy counter-narratives?

**Key metrics:**

| Metric | What it means |
|--------|---------------|
| **MTTD** | Mean Time To Detection. How long from a narrative appearing to being scored. Lower = better. |
| **MTTR** | Mean Time To Response. How long from detection to counter-narrative deployment. Lower = better. |
| **Effectiveness Rate** | % of deployments where NTI score dropped 24h after deployment. Higher = better. |
| **Total Reach** | Cumulative estimated reach of all deployed counter-narratives. |

---

### 9. NTI Trajectory

**What it shows:** The history of a specific narrative's threat score over time — before and after you deployed a counter-narrative.

**How to read the chart:**

- **Pre-deploy:** NTI score before your counter-narrative was published
- **24h after:** NTI score one day after deployment
- **72h after:** NTI score three days after deployment
- **Red line (75):** CRITICAL threshold
- **Orange line (55):** HIGH threshold

**Attribution banner:**

| Label | Meaning |
|-------|---------|
| **CAUSAL** | The NTI dropped significantly and the drop is likely caused by your counter-narrative |
| **CONTRIBUTING** | NTI dropped, but the effect size suggests partial contribution (organic factors also helped) |
| **ORGANIC DECAY** | NTI dropped, but the timing suggests the narrative was dying naturally before your deployment |
| **NEUTRAL OR WORSE** | NTI did not drop or increased — review the counter-narrative strategy |

---

## Step-by-Step: Responding to a CRITICAL Narrative

### Step 1 — Identify the threat

1. Check the **Top 5 Threats** panel
2. Note the narrative with the highest NTI score
3. Click on the narrative label to expand details (actor breakdown, source list, timeline)
4. Read the Analyst Brief for this narrative

### Step 2 — Brief your stakeholders

Use the Analyst Brief data to write a quick internal briefing:
- What is the claim being made?
- Who is making it?
- How far has it spread?
- What is our recommended response?

The system generates a full analyst brief automatically — use `GET /api/v1/narratives/{id}/brief` to retrieve it.

### Step 3 — Review and approve counter-content

1. Open the **Approval Queue** panel
2. CRITICAL narratives are auto-expanded at the top
3. Review each format carefully
4. Approve the formats you want to deploy
5. Reject or request edits on formats that need work

### Step 4 — Deploy

Once approved, deployment happens automatically to all enabled channels. You can also:
- Deploy manually: `POST /api/v1/narratives/{id}/deploy` via API
- Check deployment status in the **Deployment Status** panel

### Step 5 — Measure

After 24 hours, check the **NTI Trajectory** panel:
- Did the NTI score drop?
- Is the attribution CAUSAL or CONTRIBUTING?
- If NEUTRAL OR WORSE, consider a different framing — request a new counter-narrative generation with different instructions

---

## Common Questions

**Q: The system generated a counter-narrative with a factual error. What do I do?**
A: Click "Request Edit" in the Approval Queue. Type the specific correction needed. The system will regenerate the content and return it to PENDING status for your review.

**Q: A narrative is showing CRITICAL but I know it's actually low threat (false positive). What do I do?**
A: Use the API: `POST /api/v1/narratives/{id}/feedback` with `{"type": "SCORE_TOO_HIGH"}`. This feeds into the NTI calibration system and improves accuracy over time.

**Q: I see a narrative that isn't in the dashboard but I know it exists. How do I add it?**
A: The system collects from 25+ sources automatically. If a narrative is not appearing, the source may not be in the collection set. Contact your administrator to add the relevant RSS feed or social media account.

**Q: Can I export the analyst brief as a PDF?**
A: Yes. Use `GET /api/v1/narratives/{id}/brief/pdf`. This downloads a professional PDF report suitable for senior stakeholders.

**Q: What happens if a channel is "Offline"?**
A: The content was generated and approved but cannot be deployed to that channel. Contact your administrator to restore the channel credentials. The content remains in the deployment queue and will publish once the channel is back online.

---

## Glossary

| Term | Definition |
|------|-----------|
| **NTI** | Narrative Threat Index — composite score 0–100 measuring how dangerous a narrative is |
| **CIB** | Coordinated Inauthentic Behaviour — multiple accounts acting in coordination to artificially amplify a narrative |
| **Cluster** | A group of posts/articles sharing the same core narrative, automatically identified by the system |
| **Actor** | An individual, account, or organisation identified as contributing to a narrative |
| **Velocity** | How fast a narrative is spreading (measured by post rate change over time) |
| **Dead Letter** | An event that failed to process — your administrator monitors these |
| **Counter-narrative** | A factual, authoritative message designed to counter a hostile narrative |

---

*Guide version: 1.0 | Last updated: 2026-03-19*
*For technical issues, contact your system administrator.*
*For analyst guidance, contact your intelligence lead.*
