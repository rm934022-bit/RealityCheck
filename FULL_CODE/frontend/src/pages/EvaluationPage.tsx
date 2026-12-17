import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "motion/react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "@/api/client";
import { cardStaggerContainer, cardStaggerItem, MOTION_EASE } from "@/lib/motion";

export default function EvaluationPage() {
  const [selectedRunId, setSelectedRunId] = useState<string>("");

  const summaryQ = useQuery({
    queryKey: ["eval-summary"],
    queryFn: ({ signal }) => api.getEvaluationSummary(signal),
  });
  const compQ = useQuery({
    queryKey: ["eval-comparison"],
    queryFn: ({ signal }) => api.getEvaluationComparison(signal),
  });
  const runsQ = useQuery({
    queryKey: ["eval-runs"],
    queryFn: ({ signal }) => api.getEvaluationRuns(signal),
  });
  const failuresQ = useQuery({
    queryKey: ["eval-failures"],
    queryFn: ({ signal }) => api.getEvaluationFailures(signal),
  });
  const runDetailQ = useQuery({
    queryKey: ["eval-run-detail", selectedRunId],
    queryFn: ({ signal }) => api.getEvaluationRun(selectedRunId, signal),
    enabled: Boolean(selectedRunId),
  });

  if (summaryQ.isLoading) {
    return <div className="mx-auto max-w-7xl px-4 py-14 text-sm text-[var(--text-secondary)]">Loading EvalLab reports…</div>;
  }
  if (summaryQ.isError || !summaryQ.data) {
    return <div className="mx-auto max-w-7xl px-4 py-14 text-sm text-[var(--danger)]">Failed to load evaluation reports.</div>;
  }

  const { summary, latency_profile, offline_readiness } = summaryQ.data;
  const dev = summary.official_dev_evaluation;
  const gen = summary.generalization_benchmark_150;
  const pg = summary.priceguard_stress;
  const mt = summary.multiturn_robustness;

  const compChartData =
    compQ.data?.systems.map((s) => ({
      name: s.name.replace(/^(A|B|C)\.\s*/, ""),
      "Primary Score": Number((s.primary_score * 100).toFixed(1)),
      "Action Acc (%)": Number((s.action_accuracy * 100).toFixed(1)),
      "Grounded (%)": Number((s.grounded * 100).toFixed(1)),
      "Helpful (%)": Number((s.helpful * 100).toFixed(1)),
    })) ?? [];

  const priceGuardChartData = [
    { metric: "Detected", count: pg.detected },
    { metric: "Repaired", count: pg.repaired },
    { metric: "Blocked", count: pg.blocked },
    { metric: "Escaped", count: pg.escaped },
  ];

  const latencyChartData = [
    { stage: "Warmup (cold)", ms: latency_profile.warmup_ms },
    { stage: "Post-warmup 1st", ms: latency_profile.post_warmup_first_query_ms },
    { stage: "Warm Mean", ms: latency_profile.mean_ms },
    { stage: "Warm P50", ms: latency_profile.median_p50_ms },
    { stage: "Warm P95", ms: latency_profile.p95_ms },
  ];

  return (
    <div className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8 space-y-10">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[var(--border)] pb-6">
        <div className="space-y-1.5">
          <p className="rc-technical-meta uppercase tracking-wider text-[var(--accent)]">
            EvalLab · Stored Benchmark Artifact · Run {summary.run_id} · Commit {summary.git_commit}
          </p>
          <h1 className="rc-page-heading text-[var(--text-primary)]">Evaluation & Regression Dashboard</h1>
          <p className="rc-supporting-text max-w-3xl text-[var(--text-secondary)]">
            Stored historical benchmark artifact (Timestamp: {summary.timestamp_utc ?? "recorded"}). Official development (n=40) and synthetic/held-out datasets below represent <strong>regression benchmarks</strong>; independent blind prompts are evaluated separately via CLI without pre-inspection.
          </p>
        </div>
      </div>

      {/* Top KPI Grid */}
      <motion.section
        variants={cardStaggerContainer}
        initial="hidden"
        animate="visible"
        className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
      >
        <motion.div variants={cardStaggerItem} className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)]">
          <p className="text-xs text-[var(--text-secondary)]">Official Dev Regression (n=40)</p>
          <p className="mt-2 font-display text-3xl font-bold tabular-nums">{dev.primary_score.toFixed(4)}</p>
          <p className="mt-1 text-xs text-[var(--verified)]">
            Action {(dev.action_accuracy * 100).toFixed(0)}% · Grounded {(dev.grounded * 100).toFixed(0)}% · Helpful {(dev.helpful * 100).toFixed(0)}%
          </p>
        </motion.div>

        <motion.div variants={cardStaggerItem} className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)]">
          <p className="text-xs text-[var(--text-secondary)]">Hallucinated Prices (Dev & Gen)</p>
          <p className="mt-2 font-display text-3xl font-bold tabular-nums text-[var(--verified)]">
            {dev.hallucinated_prices + gen.hallucinated_prices}
          </p>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">
            PriceGuard stress: {pg.passed}/{pg.total} ({pg.escaped} escaped)
          </p>
        </motion.div>

        <motion.div variants={cardStaggerItem} className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)]">
          <p className="text-xs text-[var(--text-secondary)]">Synthetic Regression Suite (n={gen.total_cases})</p>
          <p className="mt-2 font-display text-3xl font-bold tabular-nums">
            {gen.passed_cases}/{gen.total_cases}
          </p>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">
            Multi-turn: {mt.passed_conversations}/{mt.total_conversations} convs ({mt.passed_turns}/{mt.total_turns} turns)
          </p>
        </motion.div>

        <motion.div variants={cardStaggerItem} className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)]">
          <p className="text-xs text-[var(--text-secondary)]">Warm Latency & LLM Tokens</p>
          <p className="mt-2 font-display text-3xl font-bold tabular-nums">
            {latency_profile.mean_ms} <span className="text-base font-normal">ms</span>
          </p>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">
            P95 {latency_profile.p95_ms} ms · FactGate {latency_profile.mean_factgate_ms} ms · {dev.tokens_in + dev.tokens_out} tok
          </p>
        </motion.div>
      </motion.section>

      {/* Charts */}
      <section className="grid gap-6 lg:grid-cols-2">
        <div className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-3">
          <div>
            <h2 className="font-display text-base font-semibold">Baseline vs RealityCheck (Dev n=40, %)</h2>
            <p className="text-xs text-[var(--text-secondary)]">Primary score (×100), action accuracy, groundedness, helpfulness.</p>
          </div>
          <div className="h-64 w-full min-w-0" aria-label="Baseline vs RealityCheck bar chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={compChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="Primary Score" fill="#967052" radius={[4, 4, 0, 0]} animationDuration={450} />
                <Bar dataKey="Action Acc (%)" fill="#047857" radius={[4, 4, 0, 0]} animationDuration={500} />
                <Bar dataKey="Grounded (%)" fill="#78716C" radius={[4, 4, 0, 0]} animationDuration={550} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-3">
          <div>
            <h2 className="font-display text-base font-semibold">PriceGuard Stress Breakdown (n={pg.total} cases)</h2>
            <p className="text-xs text-[var(--text-secondary)]">Detected, repaired, blocked, and escaped price errors.</p>
          </div>
          <div className="h-64 w-full min-w-0" aria-label="PriceGuard stress breakdown chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={priceGuardChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="metric" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#967052" radius={[4, 4, 0, 0]} animationDuration={450} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Latency Distribution Chart + Offline Readiness */}
      <section className="grid gap-6 lg:grid-cols-12">
        <div className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-3 lg:col-span-7">
          <div>
            <h2 className="font-display text-base font-semibold">Cold Warmup vs Warm Latency (ms)</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Warm sample size n={latency_profile.warm_sample_size}; peak traced memory {latency_profile.tracemalloc_peak_mb} MB.
            </p>
          </div>
          <div className="h-60 w-full min-w-0" aria-label="Latency profile chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={latencyChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="stage" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="ms" fill="#78716C" radius={[4, 4, 0, 0]} animationDuration={450} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-3 lg:col-span-5">
          <h2 className="font-display text-base font-semibold">Offline & Integrity Checks</h2>
          <div className="space-y-1.5 text-xs">
            {Object.entries(offline_readiness.checks).map(([k, ok]) => (
              <div key={k} className="flex items-center justify-between gap-2 py-1 border-b border-[var(--border)] last:border-0">
                <span className="min-w-0 break-all font-mono-code text-[var(--text-secondary)]">{k}</span>
                <span className={ok ? "shrink-0 font-semibold text-[var(--verified)]" : "shrink-0 font-semibold text-[var(--danger)]"}>
                  {ok ? "PASS" : "FAIL"}
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Run History & Known Limitations */}
      <section className="grid gap-6 lg:grid-cols-2">
        <div className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-3">
          <h2 className="font-display text-base font-semibold">Stored Evaluation Runs</h2>
          <div className="divide-y divide-[var(--border)] text-xs">
            {runsQ.data?.runs.map((r) => (
              <div key={r.run_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div className="min-w-0">
                  <span className="font-mono-code font-semibold break-all">{r.run_id}</span>
                  <span className="ml-2 text-[var(--text-secondary)]">({r.phase})</span>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedRunId((prev) => (prev === r.run_id ? "" : r.run_id))}
                  className="shrink-0 text-[var(--accent)] hover:underline"
                >
                  {selectedRunId === r.run_id ? "Hide JSON" : "Inspect JSON"}
                </button>
              </div>
            ))}
          </div>
          <AnimatePresence>
            {runDetailQ.data && (
              <motion.pre
                key={selectedRunId}
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
                transition={{ duration: 0.22, ease: MOTION_EASE }}
                className="max-h-48 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-3 font-mono-code text-[11px]"
              >
                {JSON.stringify(runDetailQ.data, null, 2)}
              </motion.pre>
            )}
          </AnimatePresence>
        </div>

        <div className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 space-y-3">
          <h2 className="font-display text-base font-semibold">Known Limitations & Failure Audit</h2>
          <p className="text-xs text-[var(--text-secondary)]">
            Current Phase 6 failure count: <span className="font-mono-code font-semibold">{failuresQ.data?.total_failures ?? 0}</span>
          </p>
          <ul className="list-disc pl-5 space-y-1.5 text-xs text-[var(--text-secondary)]">
            {summary.known_limitations.map((lim) => (
              <li key={lim}>{lim}</li>
            ))}
          </ul>
        </div>
      </section>
    </div>
  );
}
