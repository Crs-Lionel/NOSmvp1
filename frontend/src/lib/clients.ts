import { apiGet, apiPost } from "@/lib/api";
import type {
  AdminSummaryPayload,
  ActorsPayload,
  ActorDetailPayload,
  ActorNetworkPayload,
  ActorTimelinePayload,
  ActionStatusResult,
  AssignRoleRequest,
  AuditPayload,
  ApprovalActionResult,
  ApproveContentFormatRequest,
  BriefPayload,
  CampaignDetail,
  CampaignsPayload,
  CampaignTimelinePayload,
  CommandSummaryPayload,
  DeploymentActionRequest,
  DeploymentDetailPayload,
  DeploymentListPayload,
  DeploymentSummaryItem,
  DetectCampaignsRequest,
  EmptyActionRequest,
  FederationHandshakeRequest,
  FederationSignalLogPayload,
  FederationTopologyPayload,
  FederationTrustUpdateRequest,
  FlagActorBotRequest,
  FleetPayload,
  GenerateBriefRequest,
  GenerateFormatsResult,
  InvestigationSnapshotRequest,
  InvestigationSnapshotsPayload,
  LineagePayload,
  NarrativeAnnotationsPayload,
  NarrativeAnnotationRequest,
  NarrativeContextPayload,
  NarrativesPayload,
  NarrativeWorkspacePayload,
  NtiDetailPayload,
  NtiListPayload,
  NtiScoreEntry,
  NtiWeightsPayload,
  ResponseRunCreateRequest,
  ResponseRunRecord,
  ResponseRunsPayload,
  DeployNarrativeRequest,
  DeployNarrativeResult,
  ProofPointsPayload,
  SearchPayload,
  PolicyActivePayload,
  PolicyDriftPayload,
  PolicyType,
  PolicyVersionsPayload,
  RejectContentFormatRequest,
  RolesPayload,
  RequestEditRequest,
  RespondWorkspacePayload,
  SaveNtiWeightsRequest,
  SystemSummaryPayload,
  WorkspaceSnapshotPayload,
} from "@/lib/contracts";

export const workspaceClient = {
  getCommandSummary() {
    return apiGet<CommandSummaryPayload>("/api/ui/command/summary");
  },
  getNarrativeContext(narrativeId: number | string) {
    return apiGet<NarrativeContextPayload>(`/api/ui/narratives/${narrativeId}/workspace`);
  },
  getRespondWorkspace(narrativeId: number | string) {
    return apiGet<RespondWorkspacePayload>(`/api/ui/narratives/${narrativeId}/respond`);
  },
  getNarrativeWorkspace(
    narrativeId: number | string,
    path: "investigation" | "respond" | "outcomes"
  ) {
    return apiGet<NarrativeWorkspacePayload>(`/api/ui/narratives/${narrativeId}/${path}`);
  },
  getBriefWorkspace(narrativeId: number | string) {
    return apiGet<BriefPayload>(`/api/ui/narratives/${narrativeId}/brief`);
  },
  getNarrativeNti(narrativeId: number | string) {
    return apiGet<NtiDetailPayload>(`/api/ui/narratives/${narrativeId}/nti`);
  },
  getNarratives(limit = 60) {
    return apiGet<NarrativesPayload>(`/api/ui/narratives?limit=${limit}`);
  },
  getNarrativesByRisk(limit = 60, risk?: string) {
    const riskQuery = risk ? `&risk=${encodeURIComponent(risk)}` : "";
    return apiGet<NarrativesPayload>(`/api/ui/narratives?limit=${limit}${riskQuery}`);
  },
  getActors(limit = 60, orderBy = "risk_score") {
    return apiGet<ActorsPayload>(`/api/v1/actors?limit=${limit}&order_by=${orderBy}`);
  },
  getActorsByType(limit = 60, orderBy = "risk_score", actorType?: string) {
    const actorTypeQuery = actorType ? `&actor_type=${encodeURIComponent(actorType)}` : "";
    return apiGet<ActorsPayload>(
      `/api/v1/actors?limit=${limit}&order_by=${orderBy}${actorTypeQuery}`
    );
  },
  getActor(actorId: string) {
    return apiGet<ActorDetailPayload>(`/api/v1/actors/${encodeURIComponent(actorId)}`);
  },
  getActorNetwork(actorId: string) {
    return apiGet<ActorNetworkPayload>(
      `/api/v1/actors/${encodeURIComponent(actorId)}/network`
    );
  },
  getActorTimeline(actorId: string) {
    return apiGet<ActorTimelinePayload>(
      `/api/v1/actors/${encodeURIComponent(actorId)}/timeline`
    );
  },
  flagActorAsBot(actorId: string, body: FlagActorBotRequest) {
    return apiPost<ActionStatusResult>(
      `/api/v1/actors/${encodeURIComponent(actorId)}/flag-bot`,
      body
    );
  },
  getCampaigns() {
    return apiGet<CampaignsPayload>("/api/ui/campaigns");
  },
  getCampaign(campaignId: string) {
    return apiGet<CampaignDetail>(`/api/ui/campaigns/${encodeURIComponent(campaignId)}`);
  },
  getCampaignTimeline(campaignId: string) {
    return apiGet<CampaignTimelinePayload>(
      `/api/ui/campaigns/${encodeURIComponent(campaignId)}/timeline`
    );
  },
  detectCampaigns(body: DetectCampaignsRequest = {}) {
    return apiPost<ActionStatusResult>("/api/v1/admin/campaigns/detect", body);
  },
  getDeployments(status?: string, limit = 100) {
    const statusQuery = status ? `&status=${encodeURIComponent(status)}` : "";
    return apiGet<DeploymentListPayload | DeploymentSummaryItem[]>(
      `/api/v1/deployments?limit=${limit}${statusQuery}`
    );
  },
  getDeployment(deploymentId: string | number) {
    return apiGet<DeploymentDetailPayload>(
      `/api/ui/deployments/${encodeURIComponent(String(deploymentId))}`
    );
  },
  suspendDeployment(
    deploymentId: string | number,
    body: DeploymentActionRequest = {}
  ) {
    return apiPost<ActionStatusResult>(
      `/api/v1/deployments/${encodeURIComponent(String(deploymentId))}/suspend`,
      body
    );
  },
  rollbackDeployment(
    deploymentId: string | number,
    body: DeploymentActionRequest = {}
  ) {
    return apiPost<ActionStatusResult>(
      `/api/v1/deployments/${encodeURIComponent(String(deploymentId))}/rollback`,
      body
    );
  },
  searchOntology(query: string, limit = 10) {
    return apiGet<SearchPayload>(`/api/v1/ontology/search?q=${encodeURIComponent(query)}&limit=${limit}`);
  },
  getSystemSummary() {
    return apiGet<SystemSummaryPayload>("/api/ui/system/summary");
  },
  triggerPipeline(body: EmptyActionRequest = {}) {
    return apiPost<ActionStatusResult>("/api/v1/admin/pipeline/trigger", body);
  },
  getNtiScores() {
    return apiGet<NtiListPayload | NtiScoreEntry[]>("/api/v1/nti/scores/list");
  },
  getProofPoints() {
    return apiGet<ProofPointsPayload>("/api/v1/product/proof-points");
  },
  getNarrativeAnnotations(narrativeId: number | string) {
    return apiGet<NarrativeAnnotationsPayload>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/annotations`
    );
  },
  createNarrativeAnnotation(narrativeId: number | string, body: NarrativeAnnotationRequest) {
    return apiPost<unknown>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/annotations`,
      body
    );
  },
  getNarrativeLineage(narrativeId: number | string) {
    return apiGet<LineagePayload>(
      `/api/v1/lineage/narrative/${encodeURIComponent(String(narrativeId))}`
    );
  },
  getInvestigationSnapshots(narrativeId: number | string) {
    return apiGet<InvestigationSnapshotsPayload>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/snapshots`
    );
  },
  createInvestigationSnapshot(
    narrativeId: number | string,
    body: InvestigationSnapshotRequest
  ) {
    return apiPost<unknown>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/snapshots`,
      body
    );
  },
  getNarrativeResponseRuns(narrativeId: number | string, limit = 20) {
    return apiGet<ResponseRunsPayload>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/response-runs?limit=${limit}`
    );
  },
  createNarrativeResponseRun(
    narrativeId: number | string,
    body: ResponseRunCreateRequest
  ) {
    return apiPost<ResponseRunRecord>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/response-runs`,
      body
    );
  },
  deployNarrative(narrativeId: number | string, body: DeployNarrativeRequest = {}) {
    return apiPost<DeployNarrativeResult>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/deploy`,
      body
    );
  },
  generateNarrativeFormats(narrativeId: number | string) {
    return apiPost<GenerateFormatsResult>(
      `/api/v1/narratives/${encodeURIComponent(String(narrativeId))}/generate-formats`,
      {}
    );
  },
  getWorkspaceSnapshot(snapshotId: string | number) {
    return apiGet<WorkspaceSnapshotPayload>(
      `/api/v1/snapshots/${encodeURIComponent(String(snapshotId))}`
    );
  },
};

export const approvalClient = {
  approveContentFormat(formatId: number, body: ApproveContentFormatRequest) {
    return apiPost<ApprovalActionResult>(`/api/v1/responses/${formatId}/approve`, body);
  },
  rejectContentFormat(formatId: number, body: RejectContentFormatRequest) {
    return apiPost<ApprovalActionResult>(`/api/v1/responses/${formatId}/reject`, body);
  },
  requestEdit(formatId: number, body: RequestEditRequest) {
    return apiPost<ApprovalActionResult>(`/api/v1/responses/${formatId}/request-edit`, body);
  },
};

export const briefClient = {
  generateNarrativeBrief(narrativeId: number | string, body: GenerateBriefRequest = {}) {
    return apiPost<unknown>(`/api/v1/narratives/${narrativeId}/brief`, body);
  },
};

export const federationClient = {
  getTopology() {
    return apiGet<FederationTopologyPayload>("/api/v1/federation/topology");
  },
  getSignalLog(limit = 20) {
    return apiGet<FederationSignalLogPayload>(`/api/v1/federation/signals/log?limit=${limit}`);
  },
  initiateHandshake(body: FederationHandshakeRequest) {
    return apiPost<unknown>("/api/v1/federation/handshake/initiate", body);
  },
  updatePeerTrust(nodeId: string, body: FederationTrustUpdateRequest) {
    return apiPost<unknown>(`/api/v1/federation/peers/${nodeId}/trust`, body);
  },
};

export const adminClient = {
  getAdminSummary() {
    return apiGet<AdminSummaryPayload>("/api/ui/admin/tenant-summary");
  },
  getFleetStatus() {
    return apiGet<FleetPayload>("/api/v1/control/status");
  },
  releaseWorker(nodeId: string) {
    return apiPost<unknown>(`/api/v1/admin/workers/${encodeURIComponent(nodeId)}/release`, {});
  },
  getAuditLog(limit: number, offset: number) {
    return apiGet<AuditPayload>(`/api/v1/audit?limit=${limit}&offset=${offset}`);
  },
  replayNtiScores(body: EmptyActionRequest = {}) {
    return apiPost<ActionStatusResult>("/api/v1/admin/nti/replay", body);
  },
  clearQueues(body: EmptyActionRequest = {}) {
    return apiPost<ActionStatusResult>("/api/v1/admin/queues/clear", body);
  },
  getRoles() {
    return apiGet<RolesPayload>("/api/v1/rbac/roles");
  },
  assignRole(body: AssignRoleRequest) {
    return apiPost<ActionStatusResult>("/api/v1/rbac/assign", body);
  },
  getNtiWeights() {
    return apiGet<NtiWeightsPayload>("/api/v1/nti/weights");
  },
  saveNtiWeights(body: SaveNtiWeightsRequest) {
    return apiPost<ActionStatusResult>("/api/v1/admin/nti/weights", body);
  },
  activateNtiWeights(name: string, body: EmptyActionRequest = {}) {
    return apiPost<ActionStatusResult>(
      `/api/v1/admin/nti/weights/${encodeURIComponent(name)}/activate`,
      body
    );
  },
};

export const policyClient = {
  getPolicyVersions(policyType: PolicyType) {
    return apiGet<PolicyVersionsPayload>(`/api/v1/admin/policy/versions?policy_type=${policyType}&limit=20`);
  },
  getActivePolicy(policyType: PolicyType) {
    return apiGet<PolicyActivePayload>(`/api/v1/admin/policy/active?policy_type=${policyType}`);
  },
  getPolicyDrift(policyType: PolicyType) {
    return apiGet<PolicyDriftPayload>(`/api/v1/admin/policy/drift?policy_type=${policyType}`);
  },
};
