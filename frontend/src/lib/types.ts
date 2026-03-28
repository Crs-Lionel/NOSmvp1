export type RoleMode = "analyst" | "executive" | "operator" | "admin";

export type NarrativeSummary = {
  id: number;
  title: string;
  label: string;
  description?: string;
  risk?: string;
  freshness?: string;
  confidence?: string | number | null;
  velocity?: number | string | null;
};

export type TrustStatus = {
  freshness?: string | null;
  confidence?: string | number | null;
  explanation_available?: boolean;
  provenance_available?: boolean;
};

export type PolicyState = {
  human_review_required: boolean;
  approval_visible: boolean;
  audit_visible: boolean;
};

export type TenantContext = {
  tenant_id: string;
  multi_tenant: boolean;
  role_modes: Array<{ id: RoleMode; label: string; description: string }>;
};

export type NarrativeWorkspace = {
  narrative: NarrativeSummary;
  priority?: Record<string, unknown>;
  context: {
    selectedNarrativeId: number;
    routes: {
      investigate: string;
      respond: string;
      measure: string;
    };
  };
  trust: TrustStatus;
};
