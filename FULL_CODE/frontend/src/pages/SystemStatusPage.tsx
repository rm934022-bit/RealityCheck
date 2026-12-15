import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Flame } from "lucide-react";
import { api } from "@/api/client";

export default function SystemStatusPage() {
  const qc = useQueryClient();
  const [warmupMs, setWarmupMs] = useState<number | null>(null);
  const [warmupErr, setWarmupErr] = useState<string | null>(null);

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

  return (
    <div className="mx-auto max-w-5xl px-4 py-10 sm:px-6 lg:px-8 space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border)] pb-5">
        <div>
          <h1 className="font-display text-3xl font-bold">System Status & Offline Readiness</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Live backend inspection across SQLite, MiniLM, FAISS subprocess, FactGate, and optional LLM.
          </p>
        </div>
        <button
          type="button"
          onClick={() => warmupMut.mutate()}
          disabled={warmupMut.isPending}
          className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-4 py-2 text-sm font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
        >
          <Flame className="h-4 w-4" aria-hidden="true" />
          {warmupMut.isPending ? "Warming up…" : "Run Warm-Up"}
        </button>
      </div>

      {warmupMs !== null && (
        <div className="rounded-lg border border-[var(--verified)]/30 bg-[var(--verified-bg)] px-4 py-3 text-xs text-[var(--verified)]">
          Warm-up completed in {warmupMs} ms. Embedding model and FAISS worker subprocess are hot.
        </div>
      )}
      {warmupErr && (
        <div className="rounded-lg border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-4 py-3 text-xs text-[var(--danger)]">
          {warmupErr}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-2 text-xs">
          <h2 className="font-display text-sm font-semibold">SQLite & Official Dataset</h2>
          <p>Status: {readyQ.data?.ready ? "Ready" : readyQ.isError ? "Unavailable" : "Checking…"}</p>
          <p>Products: {readyQ.data?.product_count?.toLocaleString("en-IN") ?? "—"}</p>
          <p>Policy sections: {readyQ.data?.policy_section_count ?? "—"}</p>
          <p className="font-mono-code text-[11px] text-[var(--text-muted)] truncate">
            SHA-256: {readyQ.data?.catalogue_sha256 ?? "—"}
          </p>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-2 text-xs">
          <h2 className="font-display text-sm font-semibold">Hybrid Retrieval & FAISS Worker</h2>
          <p>FTS5 available: {String(retQ.data?.fts5_available ?? "—")}</p>
          <p>Semantic MiniLM active: {String(retQ.data?.semantic_available ?? "—")}</p>
          <p>Embedding model: {retQ.data?.embedding_model_id ?? "—"} ({retQ.data?.embedding_licence ?? "—"})</p>
          <p>FAISS vectors (products / policies): {retQ.data?.faiss_product_vectors ?? "—"} / {retQ.data?.faiss_policy_vectors ?? "—"}</p>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-2 text-xs">
          <h2 className="font-display text-sm font-semibold">Decision Engine & FactGate</h2>
          <p>Phase: {decQ.data?.phase ?? "—"}</p>
          <p>FactGate version: {verQ.data?.factgate_version ?? "—"}</p>
          <p>PriceGuard / PolicyVerifier / Constraints: {verQ.data ? "Active" : "—"}</p>
          <p>
            Warmed up:{" "}
            {decQ.isError || !decQ.data
              ? "Unavailable"
              : `${String(decQ.data.warmed_up)} (Stored sessions: ${decQ.data.stored_conversations_count})`}
          </p>
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-2 text-xs">
          <h2 className="font-display text-sm font-semibold">Optional Local LLM & EvalLab</h2>
          <p>Recommended model: {llmQ.data?.model_info.model_id ?? "—"} ({llmQ.data?.model_info.licence ?? "—"})</p>
          <p>
            Available / Active:{" "}
            {llmQ.isError || !llmQ.data
              ? "Unavailable"
              : `${String(llmQ.data.model_info.available)} / ${String(llmQ.data.active)}`}
          </p>
          <p className="text-[var(--text-secondary)]">{llmQ.data?.notes ?? (llmQ.isError ? "LLM status endpoint unavailable." : "")}</p>
          <p>Evaluation reports available: {evalQ.isError ? "Unavailable" : evalQ.data ? "Yes" : "—"}</p>
        </div>
      </div>
    </div>
  );
}
