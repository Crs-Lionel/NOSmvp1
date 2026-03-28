# GEMINI Project Context: NOSmvpV1.0

## Core Architectural Overview
NOSmvpV1.0 is a "distributed intelligence infrastructure" for narrative detection, analysis, and response deployment. It operates on an **IDENTIFY -> MANIPULATE -> DEPLOY -> MEASURE** flow.

### Technology Stack
- **Backend:** Python 3 (FastAPI)
- **Frontend:** TypeScript (Next.js, Tailwind CSS)
- **Databases:** PostgreSQL (Production), Redis (Queueing), SQLite (Edge/Local)
- **AI/ML:** OpenRouter, Ollama, Hugging Face (Embeddings)
- **Infrastructure:** Docker, Kubernetes, Terraform, Helm

### Key Directories & Components
- `app/api/`: REST API entry points (FastAPI). Uses `TenantMiddleware` and `ContextVar` for strict `tenant_id` isolation.
- `app/pipeline/`: Orchestrates the data lifecycle (Ingestion, Clustering, Labeling, Response).
- `app/intelligence/` & `app/response/`: LLM-driven analysis, CIB detection, and counter-narrative generation.
- `app/storage/`: Repository pattern with automated tenant filtering for SQLite and PostgreSQL.
- `frontend/`: Next.js (App Router) analyst interface with modular narrative workspaces.
- `k8s/` & `terraform/`: Multi-deployment infrastructure (SaaS, VPC, Air-gap, Edge).

### Core Mandates & Conventions
1. **Multi-tenancy:** All data and API contexts must respect `tenant_id` isolation.
2. **Auditability:** Every significant action must be recorded in the audit log with cryptographic integrity where possible.
3. **Deployment Flexibility:** Maintain compatibility for both high-scale (Postgres/K8s) and lightweight (SQLite/Docker) environments.
4. **Safety & Policy:** Integration with Open Policy Agent (OPA) for all sensitive operations.
5. **Ingestion Scope:** As of 2026-03-27, ingestion is strictly limited to Twitter, Reddit, RSS, and Browser Search (`commoncrawl`). All other collector modules and response channels (e.g., Telegram, WhatsApp, Email, YouTube, TikTok) have been permanently purged from the codebase.

## Modification History
- [2026-03-27] Initial architectural scan and `GEMINI.md` creation.
- [2026-03-27] Expanded architectural details via parallel sub-agent investigations.
- [2026-03-27] **Purge Legacy Platforms (Complete):** Deleted 26 ingestion collectors and 4 response channels. Updated `settings.py`, `sources.yaml`, `ingestion_pipeline.py`, and the test suite to excise all dead code references to unused platforms.

## Pending Tasks (Next Session)
1. **Environment Setup:** Create `venv` and run `pip install -r requirements.txt`.
2. **Configuration:** Copy `.env.example` to `.env` and configure `OPENROUTER_API_KEY`.
3. **Validation:** Run the full test suite (`python -m pytest tests/ -m unit`) to verify the massive code purge.
4. **Execution:** Start the API (`python scripts/run_api.py`) and Dashboard (`streamlit run dashboard.py`).
