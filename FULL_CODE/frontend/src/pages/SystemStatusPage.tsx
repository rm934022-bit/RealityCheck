import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Flame } from "lucide-react";
import { api } from "@/api/client";
import { useUIStore } from "@/store/useUIStore";

export default function SystemStatusPage() {
  const qc = useQueryClient();
  const { showToast } = useUIStore();
  const [warmupMs, setWarmupMs] = useState<number | null>(null);
  const [warmupErr, setWarmupErr] = useState<string | null>(null);
  const [copiedSha, setCopiedSha] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  const readyQ = useQuery({ queryKey: ["ready"], queryFn: ({ signal }) => api.getReady(signal) });
  const retQ = useQuery({ queryKey: ["ret-status"], queryFn: ({ signal }) => api.getRetrievalStatus(signal) });
  const decQ = useQuery({ queryKey: ["dec-status"], queryFn: ({ signal }) => api.getDecisionStatus(signal) });
  const verQ = useQuery({ queryKey: ["ver-status"], queryFn: ({ signal }) => api.getVerificationStatus(signal) });
  const llmQ = useQuery({ queryKey: ["llm-status"], queryFn: ({ signal }) => api.getLlmStatus(signal) });
  const evalQ = useQuery({ queryKey: ["eval-summary"], queryFn: ({ signal }) => api.getEvaluationSummary(signal) });

  const warmupMut = useMutation({
    mutationFn: () => api.warmup(),
    onSuccess: (res) => {
      setWarmupErr(null);
      setWarmupMs(res.warmup_latency_ms);
      void qc.invalidateQueries({ queryKey: ["dec-status"] });
    },
    onError: (err) => setWarmupErr(err instanceof Error ? err.message : "Warmup failed"),
  });

  const handleCopySha = async (sha: string) => {
    try {
      await navigator.clipboard.writeText(sha);
      setCopiedSha(true);
      showToast("Catalogue SHA-256 copied", "success");
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopiedSha(false), 1800);
    } catch {
      showToast("Clipboard unavailable", "warning");
    }
  };

  const sha = readyQ.data?.catalogue_sha256;

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 lg:px-8 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border)] pb-5">
        <div className="min-w-0">
          <h1 className="rc-page-heading text-[var(--text-primary)]">System Status & Offline Readiness</h1>
          <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
            Live backend inspection across SQLite, MiniLM, FAISS subprocess, FactGate, and optional LLM.
          </p>
        </div>
        <button
          type="button"
          onClick={() => warmupMut.mutate()}
          disabled={warmupMut.isPending}
          className="rc-pressable inline-flex items-center gap-2 rounded-xl bg-[var(--accent)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
        >
          <Flame className="h-4 w-4" aria-hidden="true" />
          {warmupMut.isPending ? "Warming up…" : "Run Warm-Up"}
        </button>
      </div>

      {warmupMs !== null && (
        <div className="rounded-xl border border-[var(--verified)]/30 bg-[var(--verified-bg)] px-4 py-3 text-xs text-[var(--verified)]">
          Warm-up completed in {warmupMs} ms. Embedding model and FAISS worker subprocess are hot.
        </div>
      )}
      {warmupErr && (
        <div className="rounded-xl border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-4 py-3 text-xs text-[var(--danger)]">
          {warmupErr}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <section className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-2.5 text-xs">
          <h2 className="rc-card-heading text-[var(--text-primary)]">SQLite & Official Dataset</h2>
          <p>Status: {readyQ.data?.database_ready ? "Ready" : readyQ.isError ? "Unavailable" : "Checking…"}</p>
          <p className="tabular-nums">Products: {readyQ.data?.product_count?.toLocaleString("en-IN") ?? "—"}</p>
          <p className="tabular-nums">Policy sections: {readyQ.data?.policy_section_count ?? "—"}</p>

          <div className="min-w-0 space-y-1.5 pt-1">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[var(--text-secondary)]">Catalogue SHA-256</span>
              {sha && (
                <button
                  type="button"
                  onClick={() => void handleCopySha(sha)}
                  className="rc-pressable inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                >
                  {copiedSha ? <Check className="h-3 w-3 text-[var(--verified)]" /> : <Copy className="h-3 w-3" />}
                  {copiedSha ? "Copied" : "Copy"}
                </button>
              )}
            </div>
            <p className="rc-technical-meta truncate text-[var(--text-secondary)]" title={sha ?? "—"}>
              {sha ?? "—"}
            </p>
            {sha && (
              <details className="text-[11px] text-[var(--text-secondary)]">
                <summary className="cursor-pointer hover:text-[var(--text-primary)]">Show full hash</summary>
                <p className="mt-1 break-all rc-technical-meta rounded-md bg-[var(--bg-secondary)] p-2">
                  {sha}
                </p>
              </details>
            )}
          </div>
        </section>

        <section className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-2.5 text-xs">
          <h2 className="rc-card-heading text-[var(--text-primary)]">Hybrid Retrieval & FAISS Worker</h2>
          <p>FTS5 available: {String(retQ.data?.fts5_available ?? "—")}</p>
          <p>Semantic MiniLM active: {String(retQ.data?.semantic_available ?? "—")}</p>
          <p className="break-words">
            Embedding model: {retQ.data?.embedding_model?.repo_id ?? "—"} ({retQ.data?.embedding_model?.licence ?? "—"})
          </p>
          <p className="tabular-nums">
            FAISS vectors (products / policies): {retQ.data?.product_faiss_manifest?.vector_count ?? "—"} / {retQ.data?.policy_faiss_manifest?.vector_count ?? "—"}
          </p>
        </section>

        <section className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-2.5 text-xs">
          <h2 className="rc-card-heading text-[var(--text-primary)]">Decision Engine & FactGate</h2>
          <p>Phase: {decQ.data?.phase ?? "—"}</p>
          <p className="break-words">FactGate version: {verQ.data?.factgate_version ?? "—"}</p>
          <p>PriceGuard / PolicyVerifier / Constraints: {verQ.data ? "Active" : "—"}</p>
          <p>
            Warmed up:{" "}
            {decQ.isError || !decQ.data
              ? "Unavailable"
              : `${String(decQ.data.warmed_up)} (Stored sessions: ${decQ.data.stored_conversations_count})`}
          </p>
        </section>

        <section className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-2.5 text-xs">
          <h2 className="rc-card-heading text-[var(--text-primary)]">Optional Local LLM & EvalLab</h2>
          <p className="break-words">
            Recommended model: {llmQ.data?.model_info.model_id ?? "—"} ({llmQ.data?.model_info.licence ?? "—"})
          </p>
          <p>
            Available / Active:{" "}
            {llmQ.isError || !llmQ.data
              ? "Unavailable"
              : `${String(llmQ.data.model_info.available)} / ${String(llmQ.data.active)}`}
          </p>
          <p className="text-[var(--text-secondary)]">
            {llmQ.data?.notes ?? (llmQ.isError ? "LLM status endpoint unavailable." : "")}
          </p>
          <p>Evaluation reports available: {evalQ.isError ? "Unavailable" : evalQ.data ? "Yes" : "—"}</p>
        </section>
      </div>
    </div>
  );
}
