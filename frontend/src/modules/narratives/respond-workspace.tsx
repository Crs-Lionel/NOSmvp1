"use client";

import { useState } from "react";
import { approvalClient, workspaceClient } from "@/lib/clients";
import type {
  ApprovalActionResult,
  ApprovalQueueItem,
  ApproveContentFormatRequest,
  DeployNarrativeRequest,
  DeployNarrativeResult,
  GenerateFormatsResult,
  RejectContentFormatRequest,
  RequestEditRequest,
  ResponseRunCreateRequest,
  ResponseRunRecord,
  RespondWorkspacePayload,
} from "@/lib/contracts";
import { useClientQuery, useApiActionFn } from "@/lib/queries";
import { PageHero, HeroChip } from "@/components/ui/page-hero";
import { SectionCard } from "@/components/ui/section-card";
import { MetricCard } from "@/components/ui/metric-card";
import { StatusBadge } from "@/components/ui/status-badge";
import { LoadingState } from "@/components/ui/loading-state";
import { ErrorState } from "@/components/ui/error-state";
import { useWorkspaceStore } from "@/store/workspace-store";
import { useEffect } from "react";

const REJECT_REASONS = [
  { value: "quality_concern",   label: "Quality concern" },
  { value: "factual_error",     label: "Factual error" },
  { value: "tone_mismatch",     label: "Tone mismatch" },
  { value: "policy_violation",  label: "Policy violation" },
  { value: "off_target",        label: "Off-target" },
  { value: "other",             label: "Other" },
] as const;

type RejectReason = typeof REJECT_REASONS[number]["value"];

const ANALYST_ID = "analyst"; // TODO: replace with auth context

function ApprovalCard({
  item,
  narrativeId,
}: {
  item: ApprovalQueueItem;
  narrativeId: string;
}) {
  const [mode, setMode] = useState<"idle" | "reject" | "edit">("idle");
  const [rejectReason, setRejectReason] = useState<RejectReason>("quality_concern");
  const [rejectNote, setRejectNote] = useState("");
  const [editNote, setEditNote] = useState("");
  const [approvalNote, setApprovalNote] = useState("");

  const invalidate = [
    ["ui", "narrative", narrativeId, "respond"],
    ["ui", "command"],
  ];
  const approveMutation = useApiActionFn<ApprovalActionResult, ApproveContentFormatRequest>(
    (body) => approvalClient.approveContentFormat(item.format_id, body),
    invalidate,
    { success: "Response approved." }
  );
  const rejectMutation = useApiActionFn<ApprovalActionResult, RejectContentFormatRequest>(
    (body) => approvalClient.rejectContentFormat(item.format_id, body),
    invalidate,
    { success: "Response rejected." }
  );
  const editMutation = useApiActionFn<ApprovalActionResult, RequestEditRequest>(
    (body) => approvalClient.requestEdit(item.format_id, body),
    invalidate,
    { success: "Edit requested." }
  );

  const busy =
    approveMutation.isPending || rejectMutation.isPending || editMutation.isPending;
  const done = approveMutation.isSuccess || rejectMutation.isSuccess || editMutation.isSuccess;

  const finalStatus = approveMutation.isSuccess
    ? "APPROVED"
    : rejectMutation.isSuccess
      ? "REJECTED"
      : editMutation.isSuccess
        ? "EDIT_REQUESTED"
        : item.approval_status;

  const qualityPct = item.quality_score != null ? Math.round(Number(item.quality_score) * 100) : null;
  const qualityLow = qualityPct != null && qualityPct < 60;
  const failedRules = item.policy_preview?.failed_rules ?? [];
  const warningRules = item.policy_preview?.warnings ?? [];
  const requiresApprovalNote = failedRules.some((rule) => rule.id === "critical_requires_note");
  const hardBlockers = failedRules.filter((rule) => rule.id !== "critical_requires_note");
  const approvalBlocked = hardBlockers.length > 0;
  const canApprove = !busy && !approvalBlocked && (!requiresApprovalNote || approvalNote.trim().length > 0);

  const editNoteValid = editNote.trim().length >= 10;

  function submitReject() {
    const note = rejectReason === "other" ? rejectNote.trim() : "";
    rejectMutation.mutate({
      analyst_id: ANALYST_ID,
      reason: rejectReason,
      note,
    });
  }

  function submitEdit() {
    editMutation.mutate({
      analyst_id: ANALYST_ID,
      edit_note: editNote.trim(),
    });
  }

  return (
    <div className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-4 space-y-3">
      {/* Header row */}
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <p className="text-sm font-semibold text-shell-ink">{item.format_type}</p>
          {qualityPct != null && (
            <div className="flex items-center gap-2">
              <p className={`text-xs ${qualityLow ? "text-nos-yellow" : "text-shell-muted"}`}>
                Quality: {qualityPct}%
              </p>
              {qualityLow && (
                <span className="rounded-full border border-nos-yellow/40 bg-nos-yellow/10 px-2 py-0.5 text-[10px] text-nos-yellow">
                  Low â€” review carefully
                </span>
              )}
            </div>
          )}
          {done && finalStatus && (
            <p className="text-[10px] text-shell-muted/60">
              by <span className="text-shell-muted">{ANALYST_ID}</span>
            </p>
          )}
        </div>
        <StatusBadge
          label={finalStatus || "PENDING"}
          tone={
            finalStatus === "APPROVED"
              ? "success"
              : finalStatus === "REJECTED"
                ? "danger"
                : finalStatus === "EDIT_REQUESTED"
                  ? "warn"
                  : "neutral"
          }
        />
      </div>

      {(approveMutation.error || rejectMutation.error || editMutation.error) && (
        <p className="text-xs text-nos-red">
          {(approveMutation.error || rejectMutation.error || editMutation.error)?.message}
        </p>
      )}

      {(failedRules.length > 0 || warningRules.length > 0) && (
        <div className="space-y-2">
          {failedRules.length > 0 && (
            <div className="rounded-xl border border-nos-red/20 bg-nos-red/5 p-3">
              <p className="text-[10px] uppercase tracking-[0.16em] text-nos-red/80">Approval Blocks</p>
              <div className="mt-2 space-y-1.5">
                {failedRules.map((rule) => (
                  <p key={rule.id} className="text-xs text-nos-red">
                    {rule.description || rule.id}: {rule.reason || "Blocked by policy"}
                  </p>
                ))}
              </div>
            </div>
          )}
          {warningRules.length > 0 && (
            <div className="rounded-xl border border-nos-yellow/20 bg-nos-yellow/5 p-3">
              <p className="text-[10px] uppercase tracking-[0.16em] text-nos-yellow/80">Review Warnings</p>
              <div className="mt-2 space-y-1.5">
                {warningRules.map((rule) => (
                  <p key={rule.id} className="text-xs text-nos-yellow">
                    {rule.description || rule.id}: {rule.reason || "Review recommended"}
                  </p>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {requiresApprovalNote && !done && (
        <div className="rounded-xl border border-shell-accent/20 bg-shell-accent/5 p-3 space-y-2">
          <p className="text-[10px] uppercase tracking-[0.16em] text-shell-accent/80">Approval Note Required</p>
          <textarea
            value={approvalNote}
            onChange={(e) => setApprovalNote(e.target.value)}
            placeholder="Record the approval rationale for this critical asset..."
            rows={2}
            className="w-full rounded-xl border border-shell-border/60 bg-shell-bg px-3 py-2 text-xs text-shell-ink placeholder:text-shell-muted/40 outline-none resize-none"
          />
        </div>
      )}

      {/* Reject form */}
      {mode === "reject" && !done && (
        <div className="rounded-xl border border-nos-red/20 bg-nos-red/5 p-3 space-y-3">
          <p className="text-[10px] uppercase tracking-[0.16em] text-nos-red/80">Rejection Reason</p>
          <div className="grid grid-cols-2 gap-1.5">
            {REJECT_REASONS.map((r) => (
              <label
                key={r.value}
                className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs cursor-pointer transition-colors ${
                  rejectReason === r.value
                    ? "border-nos-red/40 bg-nos-red/10 text-nos-red"
                    : "border-shell-border/60 bg-shell-panel/95 text-shell-muted hover:bg-shell-panel/95"
                }`}
              >
                <input
                  type="radio"
                  name={`reject-reason-${item.format_id}`}
                  value={r.value}
                  checked={rejectReason === r.value}
                  onChange={() => setRejectReason(r.value)}
                  className="sr-only"
                />
                <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${rejectReason === r.value ? "bg-nos-red" : "bg-shell-elevated"}`} />
                {r.label}
              </label>
            ))}
          </div>
          {rejectReason === "other" && (
            <textarea
              value={rejectNote}
              onChange={(e) => setRejectNote(e.target.value)}
              placeholder="Describe the issueâ€¦"
              rows={2}
              className="w-full rounded-xl border border-shell-border/60 bg-shell-bg px-3 py-2 text-xs text-shell-ink placeholder:text-shell-muted/40 outline-none resize-none"
            />
          )}
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={submitReject}
              className="rounded-xl bg-nos-red/20 border border-nos-red/40 px-3 py-1.5 text-xs font-semibold text-nos-red transition hover:bg-nos-red/30 disabled:opacity-40"
            >
              {rejectMutation.isPending ? "Rejectingâ€¦" : "Confirm Reject"}
            </button>
            <button type="button" onClick={() => setMode("idle")} className="text-xs text-shell-muted/60 hover:text-shell-muted px-2">
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Edit request form */}
      {mode === "edit" && !done && (
        <div className="rounded-xl border border-nos-yellow/20 bg-nos-yellow/5 p-3 space-y-2">
          <p className="text-[10px] uppercase tracking-[0.16em] text-nos-yellow/80">Edit Request Note</p>
          <textarea
            value={editNote}
            onChange={(e) => setEditNote(e.target.value)}
            placeholder="Describe the required changes (min 10 chars)â€¦"
            rows={3}
            className="w-full rounded-xl border border-shell-border/60 bg-shell-bg px-3 py-2 text-xs text-shell-ink placeholder:text-shell-muted/40 outline-none resize-none"
          />
          <div className="flex items-center justify-between">
            <span className={`text-[10px] ${editNoteValid ? "text-shell-muted/40" : "text-nos-yellow/60"}`}>
              {editNote.trim().length}/10 min
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy || !editNoteValid}
                onClick={submitEdit}
                className="rounded-xl bg-nos-yellow/20 border border-nos-yellow/40 px-3 py-1.5 text-xs font-semibold text-nos-yellow transition hover:bg-nos-yellow/30 disabled:opacity-40"
              >
                {editMutation.isPending ? "Requestingâ€¦" : "Submit Request"}
              </button>
              <button type="button" onClick={() => setMode("idle")} className="text-xs text-shell-muted/60 hover:text-shell-muted px-2">
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Action buttons â€” idle state */}
      {mode === "idle" && !done && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={!canApprove}
            onClick={() => approveMutation.mutate({ analyst_id: ANALYST_ID, note: approvalNote.trim() })}
            className="rounded-xl bg-nos-green/20 border border-nos-green/40 px-4 py-2 text-xs font-semibold text-nos-green transition hover:bg-nos-green/30 disabled:opacity-40"
          >
            {approveMutation.isPending ? "Approvingâ€¦" : "Approve"}
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => setMode("edit")}
            className="rounded-xl bg-shell-panel/90 border border-shell-border/60 px-4 py-2 text-xs font-semibold text-shell-muted transition hover:bg-shell-elevated/80 disabled:opacity-40"
          >
            Request Edit
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => setMode("reject")}
            className="rounded-xl bg-nos-red/10 border border-nos-red/30 px-4 py-2 text-xs font-semibold text-nos-red transition hover:bg-nos-red/20 disabled:opacity-40"
          >
            Reject
          </button>
        </div>
      )}

      {done && (
        <p className="text-xs text-shell-muted">
          Action recorded. Refresh to see the latest queue state.
        </p>
      )}
      {!done && approvalBlocked && (
        <p className="text-xs text-nos-red/80">
          Approval is disabled until the blocking policy checks are resolved.
        </p>
      )}
    </div>
  );
}

function RunLauncher({ narrativeId }: { narrativeId: string }) {
  const [strategy, setStrategy] = useState("rebuttal");
  const strategies = ["rebuttal", "prebunk", "counter_narrative", "fact_check", "inoculation"];
  const runAction = useApiActionFn<ResponseRunRecord, ResponseRunCreateRequest>(
    (body) => workspaceClient.createNarrativeResponseRun(narrativeId, body),
    [["ui", "narrative", narrativeId, "respond"]],
    { success: "Response run started." }
  );

  return (
    <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90 p-4 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Launch Response Run</p>
          <p className="mt-1 text-[11px] text-shell-muted/65">Start a governed execution path for the current narrative.</p>
        </div>
        <span className="rounded-full border border-shell-accent/20 bg-shell-accent/10 px-2 py-0.5 text-[10px] uppercase tracking-[0.14em] text-shell-accent">
          Operator
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <select
          value={strategy}
          onChange={(e) => setStrategy(e.target.value)}
          className="rounded-xl border border-shell-border/60 bg-shell-bg px-3 py-2 text-sm text-shell-ink outline-none"
        >
          {strategies.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <button
          type="button"
          disabled={runAction.isPending || runAction.isSuccess}
          onClick={() =>
            runAction.mutate({
              initiated_by: "analyst",
              strategy_id: strategy,
              mission_type: "counter",
            })
          }
          className="rounded-xl bg-shell-accent/20 border border-shell-accent/40 px-4 py-2 text-xs font-semibold text-shell-accent transition hover:bg-shell-accent/30 disabled:opacity-40"
        >
          {runAction.isPending ? "Launchingâ€¦" : runAction.isSuccess ? "Run Started" : "Launch Run"}
        </button>
      </div>
      {runAction.error && (
        <p className="text-xs text-nos-red">{runAction.error.message}</p>
      )}
      {runAction.isSuccess && runAction.data && (
        <p className="text-xs text-nos-green">
          Run #{runAction.data.id} started â€” status: {runAction.data.run_status}
        </p>
      )}
    </div>
  );
}

export function RespondWorkspace({ narrativeId }: { narrativeId: string }) {
  const query = useClientQuery<RespondWorkspacePayload>(
    ["ui", "narrative", narrativeId, "respond"],
    () => workspaceClient.getRespondWorkspace(narrativeId)
  );
  const setSelectedNarrativeId = useWorkspaceStore((s) => s.setSelectedNarrativeId);

  useEffect(() => {
    setSelectedNarrativeId(Number(narrativeId));
    return () => setSelectedNarrativeId(null);
  }, [narrativeId, setSelectedNarrativeId]);

  if (query.isLoading) return <LoadingState label="Loading respond workspaceâ€¦" />;
  if (query.error || !query.data) return <ErrorState message="Respond workspace unavailable." />;

  const { narrative, research_pack, response_runs, approval_queue, deployments, policy_state } =
    query.data;
  const blockedApprovals = (approval_queue || []).filter((item) => item.approval_blocked).length;
  const approvedFormats = (approval_queue || []).filter((item) => item.approval_status === "APPROVED").length;
  const activeRuns = (response_runs || []).filter((run) => run.run_status !== "COMPLETE" && run.run_status !== "FAILED").length;

  return (
    <div className="space-y-5">
      <PageHero
        kicker="Respond Deck"
        title={narrative.title}
        description={narrative.description || "Move from research pack to approved, deployable output with visible policy gates."}
      >
        <div className="flex flex-wrap items-center gap-2">
          <HeroChip
            label="Risk"
            value={narrative.risk || "LOW"}
            tone={narrative.risk === "CRITICAL" ? "danger" : narrative.risk === "HIGH" ? "warn" : "neutral"}
          />
          <HeroChip label="Queued" value={String((approval_queue || []).length)} />
          {blockedApprovals > 0 && <HeroChip label="Blocked" value={String(blockedApprovals)} tone="danger" />}
          <HeroChip label="Approved" value={String(approvedFormats)} />
          <HeroChip label="Runs" value={String(activeRuns)} />
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <WorkspacePill href={`/narratives/${narrativeId}/investigate`} label="Investigate" />
          <WorkspacePill href={`/narratives/${narrativeId}/respond`} label="Respond" active />
          <WorkspacePill href={`/narratives/${narrativeId}/measure`} label="Measure" />
        </div>
        {policy_state?.human_review_required && (
          <div className="mt-3 rounded-xl border border-nos-yellow/30 bg-nos-yellow/10 px-4 py-2 text-xs text-nos-yellow">
            Human review required before deployment.
          </div>
        )}
      </PageHero>

      <div className="grid gap-5 xl:grid-cols-[1.1fr_0.9fr]">
        {/* Left: approval queue */}
        <SectionCard
          title="Approval Queue"
          kicker="Review"
          aside={
            <div className="flex flex-wrap gap-2">
              <span className="rounded-full border border-shell-border/60 bg-shell-elevated/60 px-2 py-0.5 text-[10px] uppercase tracking-[0.14em] text-shell-muted/70">
                {(approval_queue || []).length} items
              </span>
              {blockedApprovals > 0 ? (
                <span className="rounded-full border border-nos-red/20 bg-nos-red/10 px-2 py-0.5 text-[10px] uppercase tracking-[0.14em] text-nos-red">
                  {blockedApprovals} blocked
                </span>
              ) : null}
            </div>
          }
        >
          <div className="space-y-3">
            {(approval_queue || []).length === 0 ? (
              <div className="space-y-4">
                <p className="text-sm text-shell-muted">
                  No formats awaiting approval. Generate formats first.
                </p>
                <GenerateFormatsButton narrativeId={narrativeId} />
              </div>
            ) : (
              <>
                {(approval_queue || []).map((item) => (
                  <ApprovalCard key={item.format_id} item={item} narrativeId={narrativeId} />
                ))}
                <GenerateFormatsButton narrativeId={narrativeId} label="Generate More Formats" />
              </>
            )}
          </div>
        </SectionCard>

        {/* Right: strategy + runs + deploy */}
        <div className="space-y-5">
          {/* Research pack strategy */}
          {research_pack?.response_strategy && (
            <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90 p-4 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Strategy</p>
                  <p className="mt-1 text-sm font-semibold text-shell-ink">
                    {research_pack.response_strategy.strategy_id}
                  </p>
                </div>
                <span className="rounded-full border border-shell-accent/20 bg-shell-accent/10 px-2 py-0.5 text-[10px] uppercase tracking-[0.14em] text-shell-accent">
                  Recommended
                </span>
              </div>
              <p className="text-xs text-shell-muted">
                {research_pack.response_strategy.why_this_strategy}
              </p>
            </div>
          )}

          {/* Run launcher */}
          <RunLauncher narrativeId={narrativeId} />

          {/* Active runs */}
          {(response_runs || []).length > 0 && (
            <div className="rounded-3xl border border-shell-border/60 bg-shell-panel/90 p-4 space-y-2">
              <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">Active Runs</p>
              <div className="space-y-2 text-xs text-shell-muted">
                {(response_runs || []).slice(0, 5).map((run) => (
                  <div
                    key={run.id}
                    className="flex items-center justify-between rounded-xl border border-shell-border/60 bg-shell-panel/90 px-3 py-2"
                  >
                    <span>Run #{run.id} â€” {run.strategy_id}</span>
                    <span
                      className={
                        run.run_status === "COMPLETE"
                          ? "text-nos-green"
                          : run.run_status === "FAILED"
                            ? "text-nos-red"
                            : "text-nos-yellow"
                      }
                    >
                      {run.current_stage}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Summary metrics */}
          <div className="grid grid-cols-2 gap-3">
            <MetricCard label="Queued" value={(approval_queue || []).length} />
            <MetricCard label="Deployed" value={(deployments || []).length} />
          </div>

          {/* Deploy approved formats */}
          <DeployButton narrativeId={narrativeId} approvedCount={
            (approval_queue || []).filter(
              (f) => f.approval_status === "APPROVED"
            ).length
          } />
        </div>
      </div>

      {/* Operator guidance */}
      {(research_pack?.operator_guidance || []).length > 0 && (
        <SectionCard title="Operator Guidance" kicker="Research Pack">
          <div className="space-y-2">
            {(research_pack?.operator_guidance || []).slice(0, 6).map((entry, i) => (
              <div
                key={`${entry}-${i}`}
                className="rounded-2xl border border-shell-border/60 bg-shell-panel/90 p-3 text-xs text-shell-muted"
              >
                {entry}
              </div>
            ))}
          </div>
        </SectionCard>
      )}
    </div>
  );
}


function WorkspacePill({
  href,
  label,
  active,
}: {
  href: string;
  label: string;
  active?: boolean;
}) {
  return (
    <a
      href={href}
      className={
        active
          ? "rounded-full border border-shell-accent/30 bg-shell-accent/15 px-3 py-1.5 text-sm font-medium text-shell-accent"
          : "rounded-full border border-shell-border/60 px-3 py-1.5 text-sm text-shell-muted hover:bg-shell-elevated/80"
      }
    >
      {label}
    </a>
  );
}

type DeployResult = {
  deployments_created?: number;
  details?: Array<{ channel: string; status: string }>;
};

function DeployButton({
  narrativeId,
  approvedCount,
}: {
  narrativeId: string;
  approvedCount: number;
}) {
  const deployAction = useApiActionFn<DeployNarrativeResult, DeployNarrativeRequest>(
    (body) => workspaceClient.deployNarrative(narrativeId, body),
    [
      ["ui", "narrative", narrativeId, "respond"],
      ["ui", "narrative", narrativeId, "outcomes"],
    ],
    { success: "Deployment initiated." }
  );

  const disabled = deployAction.isPending || deployAction.isSuccess || approvedCount === 0;

  return (
    <div className="rounded-3xl border border-nos-green/20 bg-nos-green/5 p-4 space-y-2">
      <p className="text-xs uppercase tracking-[0.18em] text-nos-green">Deploy</p>
      <p className="text-xs text-shell-muted">
        {approvedCount > 0
          ? `${approvedCount} format${approvedCount !== 1 ? "s" : ""} approved and ready to deploy.`
          : "Approve at least one format before deploying."}
      </p>
      <button
        type="button"
        disabled={disabled}
        onClick={() => deployAction.mutate({})}
        className="w-full rounded-xl bg-nos-green/20 border border-nos-green/40 px-4 py-2.5 text-sm font-semibold text-nos-green transition hover:bg-nos-green/30 disabled:opacity-40"
      >
        {deployAction.isPending
          ? "Deployingâ€¦"
          : deployAction.isSuccess
            ? `Deployed â€” ${deployAction.data?.deployments_created ?? 0} deployment(s) created`
            : "Deploy Approved Formats"}
      </button>
      {deployAction.error && (
        <p className="text-xs text-nos-red">{deployAction.error.message}</p>
      )}
    </div>
  );
}

function GenerateFormatsButton({
  narrativeId,
  label = "Generate Formats",
}: {
  narrativeId: string;
  label?: string;
}) {
  const action = useApiActionFn<GenerateFormatsResult, Record<string, never>>(
    () => workspaceClient.generateNarrativeFormats(narrativeId),
    [["ui", "narrative", narrativeId, "respond"]],
    { success: "Format generation queued." }
  );

  return (
    <button
      type="button"
      disabled={action.isPending || action.isSuccess}
      onClick={() => action.mutate({})}
      className="w-full rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-2.5 text-sm text-shell-muted transition hover:bg-shell-elevated/80 disabled:opacity-40"
    >
      {action.isPending ? "Generatingâ€¦" : action.isSuccess ? "Queued" : label}
    </button>
  );
}
