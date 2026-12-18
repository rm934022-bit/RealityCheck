import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw, Search } from "lucide-react";
import { api } from "@/api/client";
import type { AdminAuditEntry } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useUIStore } from "@/store/useUIStore";

export default function AdminAuditPage() {
  const qc = useQueryClient();
  const { showToast } = useUIStore();

  const [q, setQ] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [restoreTarget, setRestoreTarget] = useState<AdminAuditEntry | null>(null);

  const auditQ = useQuery({
    queryKey: ["admin-audit", q, actionFilter],
    queryFn: ({ signal }) =>
      api.admin.listAudit(
        {
          limit: 50,
          offset: 0,
          action: actionFilter || undefined,
          q: q.trim() || undefined,
        },
        signal,
      ),
  });
  const fbAuditQ = useQuery({
    queryKey: ["admin-feedback-audit"],
    queryFn: ({ signal }) => api.admin.listFeedbackAudit(50, signal),
  });

  const restoreMut = useMutation({
    mutationFn: (auditId: number) => api.admin.restoreAudit(auditId),
    onSuccess: (res) => {
      setRestoreTarget(null);
      void qc.invalidateQueries();
      showToast(
        `Restored change #${res.audit_entry.restored_from_audit_id ?? ""} (rev ${res.sync_status.revision})`,
        "success",
      );
    },
    onError: (err) => {
      showToast(err instanceof Error ? err.message : "Restore failed", "warning");
    },
  });

  const entries = auditQ.data?.items ?? [];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="rc-page-heading text-[var(--text-primary)]">Audit History</h1>
        <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
          Immutable log of sandbox product mutations, index sync outcomes, dataset revisions, and safe restoration actions.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
        <div className="relative flex-1 min-w-[220px] max-w-sm">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search product ID, username, or values…"
            aria-label="Search audit history"
            className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] pl-8 pr-3 py-1.5 text-xs"
          />
        </div>
        <select
          aria-label="Filter audit actions"
          value={actionFilter}
          onChange={(e) => setActionFilter(e.target.value)}
          className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-xs"
        >
          <option value="">All Actions</option>
          <option value="CREATE">CREATE</option>
          <option value="UPDATE">UPDATE</option>
          <option value="STOCK_UPDATE">STOCK_UPDATE</option>
          <option value="BULK_STOCK_UPDATE">BULK_STOCK_UPDATE</option>
          <option value="DELETE">DELETE</option>
          <option value="RESTORE">RESTORE</option>
          <option value="INDEX_REBUILD">INDEX_REBUILD</option>
          <option value="SANDBOX_RESET">SANDBOX_RESET</option>
        </select>
      </div>

      {entries.length === 0 ? (
        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-8 text-center text-xs text-[var(--text-secondary)]">
          {auditQ.isLoading ? "Loading audit records…" : "No administrative actions recorded matching your filters."}
        </div>
      ) : (
        <div className="space-y-3">
          {entries.map((e) => (
            <article
              key={e.audit_id}
              className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-[var(--shadow-subtle)] space-y-2.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono-code font-bold text-[var(--text-primary)]">#{e.audit_id}</span>
                  <span className="rounded-md border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-2 py-0.5 font-mono-code font-semibold">
                    {e.action}
                  </span>
                  {e.product_id && (
                    <span className="font-mono-code font-semibold text-[var(--accent)]">{e.product_id}</span>
                  )}
                  <span className="text-[var(--text-secondary)]">
                    rev {e.dataset_revision} · by {e.admin_username} · {new Date(e.timestamp_utc).toLocaleString()}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <span
                    className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                      e.sync_status === "ready"
                        ? "bg-[var(--verified-bg)] text-[var(--verified)]"
                        : "bg-[var(--danger-bg)] text-[var(--danger)]"
                    }`}
                  >
                    Sync: {e.sync_status}
                  </span>
                  {e.can_restore && (
                    <button
                      type="button"
                      onClick={() => setRestoreTarget(e)}
                      className="rc-pressable inline-flex items-center gap-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-2.5 py-1 text-[11px] font-medium hover:border-[var(--accent)]"
                    >
                      <RotateCcw className="h-3 w-3" aria-hidden="true" />
                      Restore Previous
                    </button>
                  )}
                </div>
              </div>

              {(e.previous_value || e.updated_value) && (
                <details className="text-[11px]">
                  <summary className="cursor-pointer text-[var(--accent)] hover:underline">
                    Inspect before / after snapshot
                  </summary>
                  <div className="mt-2 grid gap-3 sm:grid-cols-2">
                    <div className="rounded-lg bg-[var(--bg-secondary)] p-2.5">
                      <p className="font-semibold text-[var(--text-secondary)] mb-1">Previous Value</p>
                      <pre className="overflow-x-auto font-mono-code text-[10px]">
                        {JSON.stringify(e.previous_value, null, 2)}
                      </pre>
                    </div>
                    <div className="rounded-lg bg-[var(--bg-secondary)] p-2.5">
                      <p className="font-semibold text-[var(--text-secondary)] mb-1">Updated Value</p>
                      <pre className="overflow-x-auto font-mono-code text-[10px]">
                        {JSON.stringify(e.updated_value, null, 2)}
                      </pre>
                    </div>
                  </div>
                </details>
              )}
            </article>
          ))}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(restoreTarget)}
        title={`Revert Audit #${restoreTarget?.audit_id ?? ""} (${restoreTarget?.action ?? ""})?`}
        description="This will revert the affected sandbox record(s) to their previous snapshot and synchronize SQLite, FTS5, and FAISS immediately."
        confirmLabel="Restore Previous State"
        tone="warning"
        busy={restoreMut.isPending}
        onCancel={() => setRestoreTarget(null)}
        onConfirm={() => {
          if (restoreTarget) restoreMut.mutate(restoreTarget.audit_id);
        }}
      />

      {/* Feedback Status Review Audit Trail */}
      <section className="space-y-3 pt-2 border-t border-[var(--border)]">
        <h2 className="rc-card-heading text-[var(--text-primary)]">Feedback Status Review Audit</h2>
        {(fbAuditQ.data ?? []).length === 0 ? (
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-6 text-center text-xs text-[var(--text-secondary)]">
            {fbAuditQ.isLoading ? "Loading feedback audit entries…" : "No feedback status changes recorded yet."}
          </div>
        ) : (
          <div className="space-y-2">
            {(fbAuditQ.data ?? []).map((fa) => (
              <article
                key={fa.audit_id}
                className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-3.5 text-xs flex flex-wrap items-center justify-between gap-2"
              >
                <div className="space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono-code font-bold text-[var(--text-primary)]">#{fa.audit_id}</span>
                    <span className="font-mono-code text-[var(--accent)]">{fa.feedback_id}</span>
                    <span>
                      {fa.previous_status} → <strong>{fa.new_status}</strong>
                    </span>
                  </div>
                  {fa.admin_notes && (
                    <p className="text-[11px] text-[var(--text-secondary)]">Note: {fa.admin_notes}</p>
                  )}
                </div>
                <span className="text-[11px] text-[var(--text-muted)]">
                  by {fa.admin_username} · {new Date(fa.timestamp_utc).toLocaleString()}
                </span>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
