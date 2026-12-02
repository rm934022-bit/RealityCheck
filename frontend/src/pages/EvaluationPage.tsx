import { Fragment, useEffect, useState } from "react";
import { CheckCircle2, Play, ShieldAlert, Terminal } from "lucide-react";
import { fetchLatestEvaluation, runEvaluation } from "../api/client";
import type { EvaluationRunResponse } from "../types/api";

function formatPct(val: number | null | undefined): string {
  if (val === null || val === undefined) return "Not evaluated";
  return `${(val * 100).toFixed(1)}%`;
}

export function EvaluationPage() {
  const [evalRun, setEvalRun] = useState<EvaluationRunResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  useEffect(() => {
    fetchLatestEvaluation()
      .then(setEvalRun)
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  const handleRunSuite = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await runEvaluation();
      setEvalRun(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation execution failed.");
    } finally {
      setRunning(false);
    }
  };

  const m = evalRun?.metrics;

  const metricTiles = [
    { label: "Groundedness", value: formatPct(m?.groundedness), note: "Verifier checks passed" },
    {
      label: "Answer Helpfulness",
      value: formatPct(m?.answer_helpfulness),
      note: m?.answer_helpfulness == null ? "Requires external judge rubric" : "Measured",
    },
    { label: "Refusal Accuracy", value: formatPct(m?.refusal_accuracy), note: "Out-of-catalogue & missing specs" },
    { label: "Clarification Accuracy", value: formatPct(m?.clarification_accuracy), note: "Ambiguous singular queries" },
    { label: "Price Verification", value: formatPct(m?.price_verification), note: "Exact SQLite price match" },
    { label: "Citation Coverage", value: formatPct(m?.citation_coverage), note: "Valid policy section IDs" },
    {
      label: "Response Latency (Avg / P95)",
      value: m?.avg_latency_ms != null ? `${m.avg_latency_ms.toFixed(1)} / ${(m.p95_latency_ms ?? 0).toFixed(1)} ms` : "Not evaluated",
      note: "End-to-end pipeline",
    },
    {
      label: "Token Usage (In / Out)",
      value: m ? `${m.total_input_tokens.toLocaleString()} / ${m.total_output_tokens.toLocaleString()}` : "Not evaluated",
      note: m?.estimated_cost_usd != null ? `Est. cost: $${m.estimated_cost_usd.toFixed(4)}` : "Cost: Not applicable",
    },
  ];

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8 space-y-8">
      <div className="flex flex-col gap-4 border-b border-[#E5E5E0] pb-6 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1">
          <p className="text-xs font-mono uppercase tracking-widest text-[#14452F]">
            Judge Evaluation Workspace · RT-03
          </p>
          <h1 className="text-2xl font-semibold tracking-tight text-[#18181B]">
            System Verification &amp; Test Runner
          </h1>
          <p className="text-xs text-[#52525B]">
            Metrics below reflect live backend executions only. Unmeasured rubrics explicitly report{" "}
            <span className="font-mono">Not evaluated</span>.
          </p>
        </div>

        <button
          type="button"
          onClick={handleRunSuite}
          disabled={running}
          className="inline-flex items-center justify-center gap-2 rounded-md bg-[#14452F] px-4 py-2.5 text-xs font-medium text-white hover:bg-[#0F3524] disabled:opacity-50 transition-colors shrink-0"
        >
          <Play className="h-3.5 w-3.5" />
          {running ? "Running Test Suite..." : "Run Evaluation Suite"}
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-4 text-xs text-[#991B1B]">
          {error}
        </div>
      )}

      {evalRun?.has_run && (
        <div className="rounded-md border border-[#E5E5E0] bg-[#F3F1EC] px-4 py-3 text-xs text-[#52525B] flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-[#14452F]" />
            <span>
              Suite: <strong className="font-mono text-[#18181B]">{evalRun.suite_label}</strong> (
              {evalRun.is_official ? "Official Dataset" : "Synthetic Development Suite"})
            </span>
          </div>
          <div className="font-mono text-[11px]">
            Model: {evalRun.model_name} · Run ID: {evalRun.run_id}
          </div>
        </div>
      )}

      {/* Measured Metrics Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {metricTiles.map((tile) => (
          <div
            key={tile.label}
            className="rounded-md border border-[#E5E5E0] bg-white p-4 space-y-1.5"
          >
            <p className="text-xs text-[#52525B]">{tile.label}</p>
            <p className="text-xl font-semibold text-[#18181B] tabular-nums">{tile.value}</p>
            <p className="text-[11px] text-[#71717A]">{tile.note}</p>
          </div>
        ))}
      </div>

      {/* Test Case Results Table */}
      <div className="rounded-md border border-[#E5E5E0] bg-white overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#E5E5E0] px-5 py-3.5">
          <h2 className="text-sm font-semibold text-[#18181B]">
            Test-Case Runner Results
            {m ? ` (${m.cases_passed} / ${m.total_cases} passed)` : ""}
          </h2>
          {!evalRun?.has_run && !loading && (
            <span className="text-xs text-[#71717A]">Click &quot;Run Evaluation Suite&quot; to execute</span>
          )}
        </div>

        {loading ? (
          <div className="p-6 text-xs text-[#71717A]">Loading evaluation records...</div>
        ) : !evalRun?.has_run || !evalRun.results ? (
          <div className="p-8 text-center text-xs text-[#71717A]">
            No evaluation run stored yet. Run the suite above to inspect case-by-case expected vs actual
            behaviour.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#E5E5E0] bg-[#FAF9F6] text-[11px] uppercase tracking-wider text-[#52525B]">
                <tr>
                  <th className="px-4 py-3 font-medium">Case</th>
                  <th className="px-4 py-3 font-medium">Category &amp; Query</th>
                  <th className="px-4 py-3 font-medium">Expected Path</th>
                  <th className="px-4 py-3 font-medium">Actual Path</th>
                  <th className="px-4 py-3 font-medium">Latency</th>
                  <th className="px-4 py-3 font-medium">Tokens</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E5E5E0]">
                {evalRun.results.map((r) => {
                  const isOpen = expandedId === r.id;
                  return (
                    <Fragment key={r.id}>
                      <tr
                        onClick={() => setExpandedId(isOpen ? null : r.id)}
                        className="cursor-pointer hover:bg-[#FAF9F6]"
                      >
                        <td className="px-4 py-3 font-mono font-medium text-[#18181B] align-top">
                          {r.id}
                        </td>
                        <td className="px-4 py-3 align-top space-y-0.5 max-w-md">
                          <span className="font-medium text-[#18181B] block">{r.category}</span>
                          <span className="text-[#52525B] block">
                            {r.turns.join(" → ")}
                          </span>
                        </td>
                        <td className="px-4 py-3 font-mono text-[11px] text-[#52525B] align-top">
                          {r.expected_response_type}
                        </td>
                        <td className="px-4 py-3 font-mono text-[11px] text-[#18181B] align-top">
                          {r.actual_response_type}
                        </td>
                        <td className="px-4 py-3 font-mono tabular-nums text-[#52525B] align-top">
                          {r.latency_ms.toFixed(1)} ms
                        </td>
                        <td className="px-4 py-3 font-mono tabular-nums text-[#52525B] align-top">
                          {r.input_tokens}/{r.output_tokens}
                        </td>
                        <td className="px-4 py-3 align-top">
                          {r.passed ? (
                            <span className="inline-flex items-center gap-1 font-medium text-[#14452F]">
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Pass
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 font-medium text-[#991B1B]">
                              <ShieldAlert className="h-3.5 w-3.5" />
                              Fail
                            </span>
                          )}
                        </td>
                      </tr>
                      {isOpen && (
                        <tr key={`${r.id}-detail`} className="bg-[#FAF9F6]">
                          <td colSpan={7} className="px-4 py-3 text-xs space-y-1.5 border-t border-[#F3F1EC]">
                            <p className="text-[#52525B]">
                              <strong className="text-[#18181B]">Rule:</strong> {r.description}
                            </p>
                            <p className="text-[#52525B]">
                              <strong className="text-[#18181B]">Actual Output:</strong>{" "}
                              <span className="whitespace-pre-line">{r.actual_answer_preview}</span>
                            </p>
                            <div className="flex flex-wrap gap-4 font-mono text-[11px] text-[#71717A]">
                              <span>Expected SKUs: {r.expected_product_ids.join(", ") || "None"}</span>
                              <span>Actual SKUs: {r.actual_product_ids.join(", ") || "None"}</span>
                              <span>Policies Cited: {r.cited_policies.join(", ") || "None"}</span>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
