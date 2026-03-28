import type { NarrativeWorkspace, PolicyState, TrustStatus } from "@/lib/types";

export type PolicyType =
  | "response_approval"
  | "rbac"
  | "tenant_isolation"
  | "deployment_gate"
  | "data_lineage"
  | "federation";

export type ApprovalRuleResult = {
  id: string;
  description?: string;
  reason?: string;
  predicate?: string;
  enforcement?: "require" | "warn";
  passed?: boolean;
};

export type ApprovalPolicyPreview = {
  allow: boolean;
  action?: string;
  policy_id?: string;
  policy_source?: string;
  summary?: string;
  failed_rules?: ApprovalRuleResult[];
  warnings?: ApprovalRuleResult[];
};

export type ApprovalQueueItem = {
  format_id: number;
  narrative_id: number;
  narrative_title?: string;
  format_type: string;
  approval_status?: string;
  quality_score?: number | null;
  risk?: string;
  factual_review_status?: string;
  latest_reviewer?: string | null;
  latest_review_action?: string | null;
  created_at?: string;
  approval_blocked?: boolean;
  blocking_rule_ids?: string[];
  warning_rule_ids?: string[];
  policy_preview?: ApprovalPolicyPreview;
};

export type ThreatSummary = {
  id: number;
  title: string;
  risk: string;
  confidence?: string | number | null;
  recommended_next_action?: string;
  why_it_matters?: string;
  nti?: { composite_score?: number; confidence?: number };
};

export type CommandSummaryPayload = {
  summary: Record<string, string | number>;
  top_threats: ThreatSummary[];
  pending_approvals: ApprovalQueueItem[];
};

export type SearchResult = {
  id: string | number;
  label?: string;
  title?: string;
  type: string;
  risk?: string;
  nti_score?: number;
  composite_score?: number;
  description?: string;
};

export type SearchPayload = {
  results?: SearchResult[];
  items?: SearchResult[];
  narratives?: SearchResult[];
  actors?: SearchResult[];
};

export type ResponseRunSummary = {
  id: number;
  run_status: string;
  current_stage: string;
  strategy_id: string;
};

export type DeploymentSummary = {
  id: number;
  channel: string;
  deployment_status: string;
  created_at: string;
};

export type RespondWorkspacePayload = NarrativeWorkspace & {
  workspace: "respond";
  narrative: NarrativeWorkspace["narrative"] & { description?: string };
  trust?: TrustStatus;
  research_pack?: {
    response_strategy?: { strategy_id?: string; why_this_strategy?: string };
    operator_guidance?: string[];
  };
  response_runs?: ResponseRunSummary[];
  approval_queue?: ApprovalQueueItem[];
  deployments?: DeploymentSummary[];
  policy_state?: PolicyState;
};

export type NarrativeContextPayload = {
  narrative: {
    id: number;
    title: string;
    risk?: string;
    description?: string;
    confidence?: number | string | null;
    nti?: { composite_score?: number; confidence?: number };
  };
  trust?: { confidence?: number | string | null };
  context?: { routes?: { investigate?: string; respond?: string; measure?: string } };
};

export type LifecycleEvent = {
  id?: number;
  stage?: string;
  status?: string;
  lifecycle_stage?: string;
  transition_reason?: string;
  created_at?: string;
  timestamp?: string;
};

export type NtiDriver = {
  signal: string;
  normalized: number;
  contribution: number;
  weight: number;
  description?: string;
};

export type NtiDetailPayload = {
  available: boolean;
  nti_score?: number;
  confidence?: number;
  tier?: string;
  computed_at?: string;
  drivers: NtiDriver[];
  missing_signals?: string[];
};

export type NarrativeWorkspacePayload = {
  workspace: string;
  narrative: {
    id: number;
    title: string;
    description?: string;
    risk?: string;
    velocity?: number | string | null;
    freshness?: string;
    nti?: { composite_score?: number; confidence?: number };
  };
  trust?: { confidence?: string | number | null };
  evidence_pack?: { summary?: Record<string, number>; evidence_samples?: string[] };
  graph?: {
    summary?: Record<string, number>;
    nodes?: Array<{ id: string; label: string; type: string; risk?: string }>;
    edges?: Array<{ id: string; source: string; target: string; relationship?: string }>;
  };
  map?: { summary?: Record<string, unknown>; locations?: Array<{ id: string; label: string }> };
  lifecycle?: LifecycleEvent[] | Record<string, unknown>;
  case_history?: { annotations?: Array<{ id: number; note: string }>; snapshots?: Array<{ id: number; title: string }> };
  research_pack?: { response_strategy?: { strategy_id?: string; why_this_strategy?: string }; operator_guidance?: string[] };
  response_runs?: ResponseRunSummary[];
  approval_queue?: ApprovalQueueItem[];
  deployments?: DeploymentSummary[];
  response_learnings?: { recommended_strategy?: { strategy_id?: string; confidence?: string } };
  portfolio_effectiveness?: { effectiveness_rate?: number; total_evaluated?: number; avg_velocity_delta?: number };
  recommendations?: string[];
};

export type BriefPayload = {
  narrative_id: number;
  narrative: {
    title: string;
    description?: string;
    risk?: string;
    freshness?: string;
  };
  brief: {
    narrative_title?: string;
    narrative_description?: string;
    risk_level?: string;
    executive_summary?: string;
    key_findings?: string[];
    actors?: string[];
    recommended_action?: string;
    platforms?: string[];
    confidence_assessment?: string;
    synthesised?: boolean;
    [key: string]: unknown;
  };
  nti: NtiDetailPayload;
  version?: number;
  generated_at?: string;
};

export type GenerateBriefRequest = Record<string, never>;

export type PolicyVersion = {
  policy_id: string;
  policy_type: PolicyType | string;
  semver: string;
  environment?: string;
  description?: string;
  is_active?: boolean;
  created_at?: string;
};

export type PolicyVersionsPayload = {
  data?: PolicyVersion[];
  items?: PolicyVersion[];
  total?: number;
};

export type PolicyActivePayload = {
  active: PolicyVersion | null;
};

export type PolicyDriftEntry = {
  node_id: string;
  policy_type: PolicyType | string;
  environment?: string;
  assigned_policy_id?: string;
  acknowledged_policy_id?: string;
  acknowledged_at?: string;
  delivery_status?: string;
};

export type PolicyDriftPayload = {
  data?: PolicyDriftEntry[];
  items?: PolicyDriftEntry[];
  total?: number;
};

export type FederationPeer = {
  node_id: string;
  node_name?: string;
  trust_tier?: number;
  trust_label?: string;
  status?: string;
  last_handshake?: string;
  signals_received?: number;
  signals_sent?: number;
  environment?: string;
  endpoint?: string;
};

export type FederationTopologyPayload = {
  node_id?: string;
  environment?: string;
  deployment_mode?: string;
  cert_fingerprint?: string;
  peers?: FederationPeer[];
  summary?: {
    total_peers?: number;
    trusted_peers?: number;
    compromised_peers?: number;
    signals_exchanged_today?: number;
  };
};

export type FederationSignalLogPayload = {
  items?: Array<{
    id: string;
    peer_node_id?: string;
    direction?: string;
    signal_type?: string;
    timestamp?: string;
    trust_tier?: number;
  }>;
  total?: number;
};

export type FederationTrustUpdateRequest = {
  trust_tier: number;
};

export type FederationHandshakeRequest = {
  endpoint: string;
};

export type FleetNode = {
  node_id: string;
  node_name?: string;
  environment?: string;
  status?: string;
  nos_version?: string;
  active_workers?: number;
  queue_depth?: number;
  cpu_pct?: number;
  mem_mb?: number;
  uptime_seconds?: number;
  error_count?: number;
  last_heartbeat?: string;
};

export type FleetPayload = {
  health: {
    active_count?: number;
    total_count?: number;
    degraded_count?: number;
    offline_count?: number;
    status?: string;
  };
  nodes: FleetNode[];
};

export type AuditEvent = {
  id?: number | string;
  actor_type?: string;
  actor_id?: string;
  role?: string;
  status?: string;
  resource?: string;
  detail?: string;
  created_at?: string;
  ip_address?: string;
  chain_hash?: string;
};

export type AuditPayload = {
  items?: AuditEvent[];
  data?: AuditEvent[];
  total?: number;
  limit?: number;
  offset?: number;
};

export type NarrativeListItem = {
  id: number;
  title: string;
  description?: string;
  risk?: string;
  confidence?: number | string | null;
  freshness?: string;
  velocity?: number | string | null;
  recommended_action?: string;
  nti?: { composite_score?: number; confidence?: number };
};

export type ActorListItem = {
  id: string;
  label?: string;
  actor_type?: string;
  risk_score?: number;
  narrative_count?: number;
  source_count?: number;
  first_seen?: string;
  last_seen?: string;
};

export type NarrativesPayload = { narratives: NarrativeListItem[]; total: number };
export type ActorsPayload = { actors: ActorListItem[]; count: number };

export type ChannelStatus = {
  name?: string;
  channel_type?: string;
  status?: string;
  ready?: boolean;
  error?: string;
};

export type SystemSummaryPayload = {
  runtime_capabilities: {
    database_backend?: string;
    queue_backend?: string;
    catalog_summary?: {
      ready_sources?: number;
      degraded_sources?: number;
      total_sources?: number;
    };
    deployment_channels?: ChannelStatus[];
    collector_catalog?: Array<{
      name: string;
      ready: boolean;
      status?: string;
    }>;
  };
  trust: {
    scorecards?: Array<{
      workflow: string;
      status: string;
      trust_score: number;
      blocking_issue?: string;
    }>;
    summary?: Record<string, unknown>;
  };
  collector_runs: {
    summary?: Record<string, number>;
    items?: Array<{
      collector_name: string;
      status: string;
      finished_at: string;
      events_collected?: number;
    }>;
    total?: number;
  };
  workers: {
    summary?: Record<string, number>;
    items?: Array<{ worker_name: string; status: string; last_heartbeat?: string }>;
  };
};

export type AdminSummaryPayload = {
  tenant: { tenant_id: string; multi_tenant: boolean };
  role_modes: Array<{ id: string; label: string; description: string }>;
  runtime: { multi_tenant: boolean; database_backend: string; queue_backend: string };
  trust_summary?: Record<string, unknown>;
};

export type NtiScoreEntry = {
  narrative_id: number;
  narrative_title?: string;
  composite_score: number;
  confidence?: number;
  risk_tier?: string;
  computed_at?: string;
  signals?: Record<string, { normalized?: number; contribution?: number }>;
};

export type NtiListPayload = {
  scores?: NtiScoreEntry[];
  items?: NtiScoreEntry[];
  count?: number;
  total?: number;
};

export type ProofPointsPayload = {
  capability_proof: {
    supported_sources?: number;
    experimental_sources?: number;
    ready_sources?: number;
    deployment_channels_ready?: number;
  };
  measurement_proof: {
    evaluated_deployments?: number;
    effectiveness_rate?: number;
    confidence_label?: string;
    baseline_comparison?: Record<string, unknown>;
  };
  claims_proof: {
    can_claim_now?: number;
    needs_validation?: number;
    do_not_claim?: number;
  };
};

export type EmptyActionRequest = Record<string, never>;

export type RbacRole = {
  role: string;
  description?: string;
  permission_count?: number;
};

export type RolesPayload = {
  data?: RbacRole[];
  items?: RbacRole[];
};

export type AssignRoleRequest = {
  api_key: string;
  role: string;
  description?: string;
};

export type WeightMap = Record<string, number>;

export type WeightSet = {
  name: string;
  weights: WeightMap;
  notes?: string;
  created_at?: string;
  is_active?: boolean;
};

export type NtiWeightsPayload = {
  active: { name: string; weights: WeightMap };
  all_sets: WeightSet[];
};

export type SaveNtiWeightsRequest = {
  name: string;
  weights: WeightMap;
  notes?: string;
  activate?: boolean;
};

export type WorkspaceSnapshotPayload = {
  id: number;
  narrative_id?: number;
  title?: string;
  created_at?: string;
  analyst_id?: string;
  data?: {
    narrative?: {
      id: number;
      title: string;
      description?: string;
      risk?: string;
      nti?: { composite_score?: number; confidence?: number };
    };
    evidence_pack?: { summary?: Record<string, number>; evidence_samples?: string[] };
    graph?: {
      nodes?: Array<{ id: string; label: string; type: string }>;
      edges?: Array<{ id: string; source: string; target: string; relationship?: string }>;
    };
    lifecycle?: Array<{
      stage?: string;
      lifecycle_stage?: string;
      timestamp?: string;
      created_at?: string;
      transition_reason?: string;
    }>;
    actors?: Array<{ id: string; label: string; risk?: string }>;
  };
};

export type NarrativeAnnotation = {
  id: number;
  note: string;
};

export type NarrativeAnnotationsPayload = {
  annotations: NarrativeAnnotation[];
};

export type NarrativeAnnotationRequest = {
  analyst_id: string;
  note: string;
};

export type InvestigationSnapshotSummary = {
  id: number;
  title: string;
};

export type InvestigationSnapshotsPayload = {
  snapshots: InvestigationSnapshotSummary[];
};

export type InvestigationSnapshotRequest = {
  analyst_id: string;
  title: string;
};

export type ResponseRunCreateRequest = {
  initiated_by: string;
  strategy_id: string;
  mission_type?: string | null;
  context?: Record<string, unknown>;
};

export type ResponseRunRecord = {
  id?: number;
  run_status?: string;
  current_stage?: string;
  strategy_id?: string;
};

export type ResponseRunsPayload = {
  items?: ResponseRunRecord[];
  data?: ResponseRunRecord[];
  total?: number;
  limit?: number;
  offset?: number;
};

export type DeployNarrativeRequest = {
  channel_filter?: string[];
  format_ids?: number[];
};

export type DeployNarrativeResult = {
  deployments_created?: number;
  details?: Array<{ channel: string; status: string }>;
};

export type GeneratedFormatSummary = {
  quality?: number;
  char_count?: number;
  id?: number;
};

export type GenerateFormatsResult = {
  narrative_id: number;
  formats_generated: number;
  formats: Record<string, GeneratedFormatSummary>;
};

export type LineageEdge = {
  edge_id?: string;
  source_type?: string;
  source_id?: string;
  target_type?: string;
  target_id?: string;
  relationship?: string;
  trace_id?: string;
  created_at?: string;
};

export type LineagePayload = {
  data?: LineageEdge[];
  items?: LineageEdge[];
  total?: number;
};

export type ActorPlatform = {
  platform: string;
  handle?: string;
  url?: string;
  followers?: number;
};

export type ActorDetailPayload = {
  id: string;
  label?: string;
  actor_type?: string;
  risk_score?: number;
  first_seen?: string;
  last_seen?: string;
  source_count?: number;
  narrative_count?: number;
  bot_probability?: number;
  is_bot?: boolean;
  platforms?: ActorPlatform[];
  metadata?: Record<string, unknown>;
  properties?: Record<string, unknown>;
};

export type ActorNetworkPayload = {
  nodes?: Array<{ id: string; label: string; type: string; risk_score?: number }>;
  edges?: Array<{ source: string; target: string; relationship?: string }>;
};

export type TrajectoryPoint = {
  date?: string;
  timestamp?: string;
  nti_score?: number;
  composite_score?: number;
};

export type StageTimelineEntry = {
  stage?: string;
  timestamp?: string;
  created_at?: string;
};

export type ActorTimelinePayload = {
  trajectory?: TrajectoryPoint[];
  lifecycle?: StageTimelineEntry[];
};

export type FlagActorBotRequest = {
  analyst_id: string;
};

export type ActionStatusResult = {
  action?: string;
  status?: string;
  detail?: string;
  metadata?: unknown;
};

export type CampaignSummary = {
  id?: number | string;
  campaign_id?: string;
  display_id?: string;
  name?: string;
  title?: string;
  status?: string;
  risk_score?: number;
  risk_tier?: string;
  top_actors?: string[];
  platforms?: string[];
  narrative_count?: number;
  first_seen?: string;
  last_seen?: string;
};

export type CampaignNetworkSummary = {
  node_count?: number;
  edge_count?: number;
  top_actors?: Array<{ actor: string; score?: number }>;
};

export type CampaignsPayload = {
  active_campaigns: number;
  has_critical: boolean;
  campaigns: CampaignSummary[];
  actor_network_summary?: CampaignNetworkSummary;
};

export type DetectCampaignsRequest = Record<string, never>;

export type LinkedNarrative = {
  id: number;
  narrative_title?: string;
  risk_level?: string;
  created_at?: string;
  top_actors?: string[];
};

export type CampaignDetail = {
  campaign_id: string;
  campaign: CampaignSummary & {
    actor_fingerprint?: string;
    run_intervals_hours?: number[];
    predicted_next_peak?: string;
    attribution?: string;
  };
  linked_narratives: LinkedNarrative[];
};

export type CampaignTimelinePayload = {
  trajectory?: TrajectoryPoint[];
  lifecycle?: StageTimelineEntry[];
};

export type DeploymentSummaryItem = {
  id: number;
  narrative_id: number;
  narrative_title?: string;
  channel: string;
  deployment_status: string;
  created_at: string;
  response_id?: number;
};

export type DeploymentListPayload = {
  deployments?: DeploymentSummaryItem[];
  items?: DeploymentSummaryItem[];
  total?: number;
  count?: number;
};

export type DeploymentDetailPayload = {
  id: number;
  narrative_id: number;
  narrative_title: string;
  response_id: number;
  channel: string;
  deployment_status: string;
  created_at: string;
  narrative_route?: string;
};

export type DeploymentActionRequest = Record<string, never>;

export type ApprovalActionResult = {
  format_id?: number;
  status?: string;
};

export type ApproveContentFormatRequest = {
  analyst_id: string;
  note?: string;
  expected_version?: number | null;
};

export type RejectContentFormatRequest = {
  analyst_id: string;
  reason?: string;
  note?: string;
  expected_version?: number | null;
};

export type RequestEditRequest = {
  analyst_id: string;
  edit_note: string;
  expected_version?: number | null;
};
