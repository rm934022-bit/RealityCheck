import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, RotateCcw, ShieldCheck } from "lucide-react";
import { api } from "@/api/client";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { useUIStore } from "@/store/useUIStore";

export default function AdminSettingsPage() {
  const qc = useQueryClient();
  const { showToast, catalogueMode, setCatalogueMode, clearSandboxSessions } = useUIStore();
  const [resetOpen, setResetOpen] = useState(false);
  const [clearConvs, setClearConvs] = useState(false);

  const idxQ = useQuery({
    queryKey: ["admin-index-status"],
    queryFn: ({ signal }) => api.admin.getIndexStatus(signal),
  });

  const modeQ = useQuery({
    queryKey: ["mode-status", catalogueMode],
    queryFn: ({ signal }) => api.getModeStatus(signal),
  });

  const rebuildMut = useMutation({
    mutationFn: () => api.admin.rebuildIndexes(),
    onSuccess: (st) => {
      void qc.invalidateQueries();
      showToast(`Sandbox indexes rebuilt & verified (${st.last_sync_duration_ms} ms)`, "success");
    },
    onError: (err) => showToast(err instanceof Error ? err.message : "Rebuild failed", "warning"),
  });

  const resetMut = useMutation({
    mutationFn: () => api.admin.resetSandbox({ confirm: true, clear_conversations: clearConvs }),
    onSuccess: (res) => {
      setResetOpen(false);
      if (clearConvs) {
        clearSandboxSessions();
      }
      void qc.invalidateQueries();
      showToast(
        `Sandbox reset to Official baseline (${res.product_count.toLocaleString("en-IN")} products · rev ${res.sandbox_revision})`,
        "success",
      );
    },
    onError: (err) => showToast(err instanceof Error ? err.message : "Reset failed", "warning"),
  });

  const st = idxQ.data;
  const md = modeQ.data;

  return (
    <div className="max-w-4xl space-y-6">
      <div>
        <h1 className="rc-page-heading text-[var(--text-primary)]">Sandbox Settings & Index Controls</h1>
        <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
          Inspect Official/Sandbox isolation, verify FTS5 + FAISS manifests, rebuild indexes, or restore Sandbox to the clean 5,000-product Official baseline.
        </p>
      </div>

      {/* Isolation Status Card */}
      <section className="rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="rc-card-heading text-[var(--text-primary)] flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[var(--verified)]" aria-hidden="true" />
            Competition Dataset Isolation
          </h2>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setCatalogueMode(catalogueMode === "official" ? "sandbox" : "official");
                qc.clear();
              }}
              className="rc-pressable rounded-lg border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-3 py-1.5 font-medium hover:border-[var(--accent)]"
            >
              Active View Mode: {catalogueMode.toUpperCase()} (Click to Switch)
            </button>
          </div>
        </div>
        <dl className="grid gap-3 sm:grid-cols-2 pt-1 tabular-nums">
          <div>
            <dt className="text-[var(--text-secondary)]">Official Competition Files Integrity</dt>
            <dd className="font-semibold text-[var(--verified)]">
              {md?.official_checksum_ok ? `100% Verified (${md.official_product_count.toLocaleString("en-IN")} SKUs immutable)` : "Checking…"}
            </dd>
          </div>
          <div>
            <dt className="text-[var(--text-secondary)]">Sandbox Namespace</dt>
            <dd className="font-semibold text-[var(--text-primary)]">
              {st ? `rev ${st.revision} · ${st.product_count.toLocaleString("en-IN")} SKUs` : "—"}
            </dd>
          </div>
        </dl>
      </section>

      {/* Index Synchronization Card */}
      <section className="rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="rc-card-heading text-[var(--text-primary)]">Sandbox Retrieval Index Synchronization</h2>
            <p className="text-[var(--text-secondary)]">
              FTS5 lexical DB, MiniLM FAISS embeddings, manifest SHA-256, and runtime caches.
            </p>
          </div>
          <button
            type="button"
            onClick={() => rebuildMut.mutate()}
            disabled={rebuildMut.isPending}
            className="rc-pressable inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-3.5 py-2 font-medium hover:border-[var(--accent)] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${rebuildMut.isPending ? "animate-spin" : ""}`} />
            {rebuildMut.isPending ? "Rebuilding…" : "Rebuild & Verify Indexes"}
          </button>
        </div>

        {st && (
          <dl className="grid gap-3 sm:grid-cols-3 tabular-nums">
            <div className="rounded-xl bg-[var(--bg-secondary)] p-3">
              <dt className="text-[var(--text-secondary)]">Sync Status</dt>
              <dd className="mt-0.5 font-semibold">{st.status.toUpperCase()}</dd>
            </div>
            <div className="rounded-xl bg-[var(--bg-secondary)] p-3">
              <dt className="text-[var(--text-secondary)]">FTS5 Lexical Index</dt>
              <dd className="mt-0.5 font-semibold">
                {st.fts5_product_count.toLocaleString("en-IN")} ({st.fts5_current ? "Current" : "Out of sync"})
              </dd>
            </div>
            <div className="rounded-xl bg-[var(--bg-secondary)] p-3">
              <dt className="text-[var(--text-secondary)]">FAISS Vector Index</dt>
              <dd className="mt-0.5 font-semibold">
                {st.faiss_vector_count.toLocaleString("en-IN")} ({st.faiss_current ? "Current" : "Out of sync"})
              </dd>
            </div>
          </dl>
        )}
      </section>

      {/* Safe Sandbox Reset */}
      <section className="rounded-2xl border border-[var(--danger)]/30 bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-3 text-xs">
        <h2 className="rc-card-heading text-[var(--text-primary)]">Reset Sandbox Catalogue</h2>
        <p className="text-[var(--text-secondary)]">
          Restores the isolated Sandbox database and FTS5/FAISS indexes from the clean immutable 5,000-product Official baseline. Official dataset & competition predictions are never affected.
        </p>
        <button
          type="button"
          onClick={() => setResetOpen(true)}
          className="rc-pressable inline-flex items-center gap-1.5 rounded-xl border border-[var(--danger)]/40 bg-[var(--danger-bg)] px-4 py-2 font-medium text-[var(--danger)] hover:opacity-90"
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          Reset Sandbox to Official Baseline
        </button>
      </section>

      <ConfirmDialog
        open={resetOpen}
        title="Reset Sandbox to Official 5,000-Product Baseline?"
        description="All created, edited, or deleted sandbox products and stock overrides will revert cleanly to the immutable Official baseline."
        confirmLabel="Reset Sandbox Now"
        tone="danger"
        busy={resetMut.isPending}
        onCancel={() => setResetOpen(false)}
        onConfirm={() => resetMut.mutate()}
      >
        <label className="flex items-center gap-2 text-xs text-[var(--text-primary)]">
          <input
            type="checkbox"
            checked={clearConvs}
            onChange={(e) => setClearConvs(e.target.checked)}
          />
          Also clear Sandbox conversation history
        </label>
      </ConfirmDialog>
    </div>
  );
}
