"use client";

import { useState } from "react";
import { Button, Card, Callout, FormGroup, HTMLSelect, InputGroup, Tag } from "@blueprintjs/core";
import { adminClient } from "@/lib/clients";
import type { ActionStatusResult, AssignRoleRequest, RbacRole, RolesPayload } from "@/lib/contracts";
import { useApiActionFn, useClientQuery } from "@/lib/queries";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { STALE } from "@/lib/query-client";

const ROLE_HIERARCHY = ["viewer", "analyst", "operator", "admin", "super_admin"] as const;
const ROLE_COLORS: Record<string, string> = {
  viewer: "border-shell-border/60 bg-shell-panel/90 text-shell-muted",
  analyst: "border-shell-accent/20 bg-shell-accent/10 text-shell-ink",
  operator: "border-shell-muted/20 bg-shell-panel/40 text-shell-ink",
  admin: "border-shell-warning/20 bg-shell-warning/10 text-shell-warning",
  super_admin: "border-shell-danger/20 bg-shell-danger/10 text-shell-danger",
};

function roleColor(role: string): string {
  return ROLE_COLORS[role] ?? ROLE_COLORS.viewer;
}

export default function RbacPage() {
  const [apiKey, setApiKey] = useState("");
  const [selectedRole, setSelectedRole] = useState<string>("analyst");
  const [description, setDescription] = useState("");

  const rolesQuery = useClientQuery<RolesPayload>(
    ["rbac", "roles"],
    () => adminClient.getRoles(),
    { staleTime: STALE.static }
  );

  const assignAction = useApiActionFn<ActionStatusResult, AssignRoleRequest>(
    adminClient.assignRole,
    [["rbac", "roles"]],
    { success: `Role "${selectedRole}" assigned successfully.` }
  );

  const roles: RbacRole[] = rolesQuery.data?.data ?? rolesQuery.data?.items ?? [];

  return (
    <div className="space-y-5">
      <Card className="bp6-card border border-shell-border/60 bg-shell-panel/90 p-5 shadow-chrome">
        <p className="text-xs uppercase tracking-[0.24em] text-shell-muted">Administration</p>
        <h2 className="mt-1 text-2xl font-semibold text-shell-ink">Role Assignment</h2>
        <p className="mt-1.5 text-sm text-shell-muted">
          Assign RBAC roles to API keys. Roles are cumulative - each inherits all lower-tier permissions.
        </p>
      </Card>

      <div className="grid gap-4 md:grid-cols-3">
        <MetricCard label="Defined Roles" value={roles.length} />
        <MetricCard label="Selected Role" value={selectedRole.replace("_", " ")} />
        <MetricCard label="API Key Set" value={apiKey.trim() ? "YES" : "NO"} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {ROLE_HIERARCHY.map((r, i) => (
          <div key={r} className="flex items-center gap-2">
            <Tag minimal className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.14em] ${roleColor(r)}`}>
              {r.replace("_", " ")}
            </Tag>
            {i < ROLE_HIERARCHY.length - 1 ? <span className="text-xs text-shell-muted/40">â†’</span> : null}
          </div>
        ))}
      </div>

      <div className="grid gap-5 xl:grid-cols-[0.9fr_1.1fr]">
        <SectionCard title="Defined Roles" kicker={`${roles.length} roles`}>
          {rolesQuery.isLoading ? (
            <LoadingState label="Loading roles..." />
          ) : rolesQuery.error ? (
            <ErrorState message="Unable to load roles. Admin access required." />
          ) : (
            <div className="space-y-3">
              {ROLE_HIERARCHY.map((rName) => {
                const role = roles.find((r) => r.role === rName);
                return (
                  <Card key={rName} className={`bp6-card border p-4 ${roleColor(rName)}`}>
                    <div className="flex items-center justify-between gap-3">
                      <p className="text-sm font-semibold capitalize">{rName.replace("_", " ")}</p>
                      {role?.permission_count != null ? (
                        <Tag minimal className="border border-shell-border/60 bg-shell-panel/90 text-[10px] text-shell-muted">
                          {role.permission_count} permissions
                        </Tag>
                      ) : null}
                    </div>
                    {role?.description ? <p className="mt-1.5 text-xs opacity-70 leading-relaxed">{role.description}</p> : null}
                  </Card>
                );
              })}
            </div>
          )}
        </SectionCard>

        <SectionCard title="Assign Role" kicker="API Key â†’ Role">
          <div className="space-y-4">
            <Callout intent="primary" className="bp6-callout">
              Role assignment requires admin access. The API key below is the key being assigned a role, not your auth key.
            </Callout>

            <FormGroup label="Target API Key" labelFor="api-key" labelInfo="required">
              <InputGroup
                id="api-key"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="sk-xxxxxxxxxxxxxxxx"
                large
                fill
                className="font-mono"
              />
            </FormGroup>

            <FormGroup label="Role" labelInfo="required">
              <div className="grid gap-2 sm:grid-cols-2">
                {ROLE_HIERARCHY.map((r) => (
                  <Button
                    key={r}
                    fill
                    intent={selectedRole === r ? "primary" : "none"}
                    minimal={selectedRole !== r}
                    className="justify-start rounded-xl"
                    onClick={() => setSelectedRole(r)}
                  >
                    {r.replace("_", " ")}
                  </Button>
                ))}
              </div>
            </FormGroup>

            <FormGroup label="Description" labelInfo="optional" helperText="Helpful for tracking why the role was assigned.">
              <InputGroup
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="e.g. External analyst - read-only access"
                fill
              />
            </FormGroup>

            <Button
              intent="primary"
              fill
              large
              disabled={!apiKey.trim() || assignAction.isPending}
              onClick={() =>
                assignAction.mutate({
                  api_key: apiKey.trim(),
                  role: selectedRole,
                  description: description.trim() || undefined,
                })
              }
            >
              {assignAction.isPending ? "Assigning..." : `Assign "${selectedRole.replace("_", " ")}" role`}
            </Button>

            {assignAction.isSuccess && assignAction.data?.detail ? (
              <Callout intent="success" className="bp6-callout">
                {assignAction.data.detail}
              </Callout>
            ) : null}
            {assignAction.error ? <p className="text-xs text-nos-red">{assignAction.error.message}</p> : null}
          </div>
        </SectionCard>
      </div>
    </div>
  );
}

