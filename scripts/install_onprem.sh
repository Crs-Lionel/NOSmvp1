#!/usr/bin/env bash
# Narrative OS — On-Premises Installer
# ─────────────────────────────────────────────────────────────────────────────
# Usage:
#   ./scripts/install_onprem.sh             # interactive standard install
#   ./scripts/install_onprem.sh --air-gap   # air-gap mode (Ollama LLM, offline)
#   ./scripts/install_onprem.sh --dry-run   # print actions without executing
#
# Prerequisites: docker, kubectl, helm (checked automatically)
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

AIRGAP=false
DRY_RUN=false
HELM_VALUES="helm/narrative-os/values-onprem.yaml"
NAMESPACE="narrative-os"
RELEASE="narrative-os"

# ── Parse flags ───────────────────────────────────────────────────────────────
for arg in "$@"; do
  case $arg in
    --air-gap)   AIRGAP=true; HELM_VALUES="helm/narrative-os/values-airgap.yaml" ;;
    --dry-run)   DRY_RUN=true ;;
  esac
done

log()  { echo "[NOS] $*"; }
warn() { echo "[NOS WARN] $*" >&2; }
run()  {
  if $DRY_RUN; then
    echo "[DRY RUN] $*"
  else
    eval "$*"
  fi
}

# ── 1. Prerequisites check ────────────────────────────────────────────────────
log "Checking prerequisites..."
for tool in docker kubectl helm; do
  if ! command -v "$tool" &>/dev/null; then
    echo "ERROR: '$tool' is required but not found in PATH." >&2
    echo "Install it and re-run this script." >&2
    exit 1
  fi
done
log "Prerequisites OK."

# ── 2. Collect configuration ─────────────────────────────────────────────────
log "Collecting configuration..."

read -r -s -p "  POSTGRES_PASSWORD (min 16 chars): " POSTGRES_PASSWORD; echo
read -r -s -p "  GRAFANA_PASSWORD: " GRAFANA_PASSWORD; echo
read -r -s -p "  API_ADMIN_KEY: " API_ADMIN_KEY; echo
read -r -s -p "  API_VIEWER_KEY: " API_VIEWER_KEY; echo
read -r -s -p "  AUDIT_EXPORT_SECRET: " AUDIT_EXPORT_SECRET; echo

if $AIRGAP; then
  read -r -p "  OLLAMA_ENDPOINT [http://ollama:11434]: " OLLAMA_ENDPOINT
  OLLAMA_ENDPOINT="${OLLAMA_ENDPOINT:-http://ollama:11434}"
  OPENROUTER_API_KEY="airgap-disabled"
else
  read -r -s -p "  OPENROUTER_API_KEY: " OPENROUTER_API_KEY; echo
  OLLAMA_ENDPOINT="http://ollama:11434"
fi

read -r -p "  APP_ENV [production]: " APP_ENV
APP_ENV="${APP_ENV:-production}"

# ── 3. k3s install ────────────────────────────────────────────────────────────
if ! command -v k3s &>/dev/null; then
  log "k3s not found — installing..."
  if $AIRGAP; then
    warn "Air-gap mode: ensure k3s binary and install script are available locally."
    run "INSTALL_K3S_SKIP_DOWNLOAD=true ./k3s-install.sh"
  else
    run "curl -sfL https://get.k3s.io | sh -"
  fi
else
  log "k3s already installed — skipping."
fi

# ── 4. Wait for k3s to be ready ───────────────────────────────────────────────
log "Waiting for k3s node to be Ready..."
if ! $DRY_RUN; then
  for i in $(seq 1 30); do
    if kubectl get nodes 2>/dev/null | grep -q " Ready"; then
      log "Node is Ready."
      break
    fi
    sleep 5
    if [ "$i" -eq 30 ]; then
      echo "ERROR: k3s node did not become Ready in 150s." >&2
      exit 1
    fi
  done
fi

# ── 5. Create namespace ───────────────────────────────────────────────────────
run "kubectl create namespace $NAMESPACE --dry-run=client -o yaml | kubectl apply -f -"

# ── 6. Helm deploy ────────────────────────────────────────────────────────────
log "Deploying Narrative OS via Helm..."
run "helm upgrade --install $RELEASE ./helm/narrative-os \
  -f $HELM_VALUES \
  --namespace $NAMESPACE \
  --set secrets.provider=env \
  --set-string 'extraEnv.POSTGRES_PASSWORD=$POSTGRES_PASSWORD' \
  --set-string 'extraEnv.GRAFANA_PASSWORD=$GRAFANA_PASSWORD' \
  --set-string 'extraEnv.API_ADMIN_KEY=$API_ADMIN_KEY' \
  --set-string 'extraEnv.API_VIEWER_KEY=$API_VIEWER_KEY' \
  --set-string 'extraEnv.OPENROUTER_API_KEY=$OPENROUTER_API_KEY' \
  --set-string 'extraEnv.OLLAMA_ENDPOINT=$OLLAMA_ENDPOINT' \
  --set-string 'extraEnv.AUDIT_EXPORT_SECRET=$AUDIT_EXPORT_SECRET' \
  --set-string 'extraEnv.APP_ENV=$APP_ENV' \
  --wait --timeout 10m"

# ── 7. Wait for rollout ───────────────────────────────────────────────────────
log "Waiting for API rollout..."
run "kubectl rollout status deployment/${RELEASE}-api -n $NAMESPACE --timeout=5m"

# ── 8. Post-install summary ───────────────────────────────────────────────────
API_PORT=$(kubectl get svc ${RELEASE}-api -n $NAMESPACE -o jsonpath='{.spec.ports[0].nodePort}' 2>/dev/null || echo "8000")

log ""
log "─────────────────────────────────────────────────────"
log "Narrative OS installed successfully."
log ""
log "  API:        http://localhost:${API_PORT}/api/v1/health"
log "  Dashboard:  http://localhost:8501"
log "  Grafana:    http://localhost:3000  (admin / your-grafana-password)"
log ""
log "  Health check:  curl http://localhost:${API_PORT}/api/v1/health"
log "  View pods:     kubectl get pods -n $NAMESPACE"
log "  View logs:     kubectl logs -n $NAMESPACE -l app=${RELEASE}-api -f"
log ""
if $AIRGAP; then
  log "  Air-gap mode: LLM backend is Ollama at $OLLAMA_ENDPOINT"
  log "  Ensure Ollama model is loaded: kubectl exec -n $NAMESPACE deploy/ollama -- ollama pull mistral"
fi
log "─────────────────────────────────────────────────────"
