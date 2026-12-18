import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, AlertTriangle, CheckCircle2, Database, Layers, MessageSquareWarning, Package, PackagePlus, ThumbsUp } from "lucide-react";
import { api } from "@/api/client";
import { formatInr } from "@/lib/utils";

export default function AdminDashboardPage() {
  const dashQ = useQuery({
    queryKey: ["admin-dashboard"],
    queryFn: ({ signal }) => api.admin.getDashboard(signal),
  });
  const fbSummaryQ = useQuery({
    queryKey: ["admin-feedback-summary"],
    queryFn: ({ signal }) => api.admin.getFeedbackSummary(signal),
  });

  if (dashQ.isLoading) {
    return <div className="py-10 text-sm text-[var(--text-secondary)]">Loading live sandbox metrics…</div>;
  }

  if (dashQ.isError || !dashQ.data) {
    return (
      <div className="rounded-xl border border-[var(--danger)]/35 bg-[var(--danger-bg)] p-4 text-sm text-[var(--danger)]">
        Failed to load sandbox dashboard statistics.
      </div>
    );
  }

  const d = dashQ.data;
  const chartData = d.category_distribution.map((c) => ({
    name: c.category.length > 16 ? `${c.category.slice(0, 15)}…` : c.category,
    fullCategory: c.category,
    InStock: c.in_stock,
    LowStock: c.low_stock,
    OutOfStock: c.out_of_stock,
  }));

  const syncOk = d.index_sync.status === "ready" && d.index_sync.fts5_current && d.index_sync.faiss_current;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="rc-page-heading text-[var(--text-primary)]">Admin Overview</h1>
          <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
            Live SQLite feedback metrics and isolated sandbox inventory readiness (Official catalogue:{" "}
            {d.official_checksum_ok ? `${d.official_product_count.toLocaleString("en-IN")} immutable` : "checksum warning"}).
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/admin/feedback"
            className="rc-pressable rounded-xl bg-[var(--accent)] px-4 py-2 text-xs font-medium text-white hover:bg-[var(--accent-hover)]"
          >
            Review Feedback
          </Link>
          <Link
            to="/admin/products/new"
            className="rc-pressable rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] px-4 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]"
          >
            + Add Product
          </Link>
          <Link
            to="/admin/catalogue"
            className="rc-pressable rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] px-4 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-secondary)]"
          >
            Manage Catalogue
          </Link>
        </div>
      </div>

      {/* Live Customer Feedback Summary */}
      {fbSummaryQ.data && (
        <section className="rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="rc-card-heading text-[var(--text-primary)] flex items-center gap-2">
              <MessageSquareWarning className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
              Customer Feedback &amp; Missing Product Demand
            </h2>
            <Link to="/admin/feedback" className="text-xs text-[var(--accent)] hover:underline">
              Open feedback queue →
            </Link>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-main)] p-3">
              <p className="text-[11px] text-[var(--text-secondary)]">Total Feedback</p>
              <p className="mt-1 font-display text-xl font-bold tabular-nums">
                {fbSummaryQ.data.total_feedback}
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-main)] p-3">
              <p className="text-[11px] text-[var(--text-secondary)] flex items-center gap-1">
                <ThumbsUp className="h-3 w-3 text-[var(--verified)]" /> Positive / Negative
              </p>
              <p className="mt-1 font-display text-xl font-bold tabular-nums">
                <span className="text-[var(--verified)]">{fbSummaryQ.data.positive_count}</span>
                {" / "}
                <span className="text-[var(--danger)]">{fbSummaryQ.data.negative_count}</span>
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-main)] p-3">
              <p className="text-[11px] text-[var(--text-secondary)] flex items-center gap-1">
                <PackagePlus className="h-3 w-3 text-[var(--accent)]" /> Missing Product Requests
              </p>
              <p className="mt-1 font-display text-xl font-bold tabular-nums text-[var(--accent)]">
                {fbSummaryQ.data.missing_product_count}
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-main)] p-3">
              <p className="text-[11px] text-[var(--text-secondary)]">Incorrect-Answer Reports</p>
              <p className="mt-1 font-display text-xl font-bold tabular-nums text-[var(--warning)]">
                {fbSummaryQ.data.incorrect_answer_count}
              </p>
            </div>
            <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-main)] p-3">
              <p className="text-[11px] text-[var(--text-secondary)]">Pending / Resolved</p>
              <p className="mt-1 font-display text-xl font-bold tabular-nums">
                <span className="text-[var(--warning)]">
                  {fbSummaryQ.data.pending_count + fbSummaryQ.data.under_review_count}
                </span>
                {" / "}
                <span className="text-[var(--verified)]">{fbSummaryQ.data.resolved_count}</span>
              </p>
            </div>
          </div>

          {fbSummaryQ.data.top_missing_products.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-[var(--text-secondary)] font-medium">Top requested unavailable items:</span>
              {fbSummaryQ.data.top_missing_products.slice(0, 6).map((item) => (
                <span
                  key={item.requested_term}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg-main)] px-2.5 py-1"
                >
                  <span className="font-medium text-[var(--text-primary)]">{item.requested_term}</span>
                  <span className="font-mono-code text-[11px] text-[var(--accent)]">×{item.request_count}</span>
                </span>
              ))}
            </div>
          )}
        </section>
      )}

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {[
          { label: "Total Products", val: d.total_products, tone: "text-[var(--text-primary)]" },
          { label: "In Stock", val: d.in_stock_count, tone: "text-[var(--verified)]" },
          { label: "Low Stock", val: d.low_stock_count, tone: "text-[var(--warning)]" },
          { label: "Out of Stock", val: d.out_of_stock_count, tone: "text-[var(--danger)]" },
          { label: "Archived / Removed", val: d.archived_count, tone: "text-[var(--text-secondary)]" },
        ].map((kpi) => (
          <div
            key={kpi.label}
            className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-[var(--shadow-subtle)]"
          >
            <p className="text-xs font-medium text-[var(--text-secondary)]">{kpi.label}</p>
            <p className={`mt-1.5 font-display text-2xl font-bold tabular-nums ${kpi.tone}`}>
              {kpi.val.toLocaleString("en-IN")}
            </p>
          </div>
        ))}
      </div>

      {/* Search Index Synchronization Status + Category Chart */}
      <div className="grid gap-6 lg:grid-cols-12">
        <section className="min-w-0 lg:col-span-5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="rc-card-heading text-[var(--text-primary)] flex items-center gap-2">
              <Database className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
              Search Index Readiness
            </h2>
            <span
              className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-medium ${
                syncOk
                  ? "border-[var(--verified)]/30 bg-[var(--verified-bg)] text-[var(--verified)]"
                  : "border-[var(--danger)]/35 bg-[var(--danger-bg)] text-[var(--danger)]"
              }`}
            >
              {syncOk ? <CheckCircle2 className="h-3.5 w-3.5" /> : <AlertTriangle className="h-3.5 w-3.5" />}
              {d.index_sync.status.toUpperCase()}
            </span>
          </div>

          <dl className="grid grid-cols-2 gap-3 pt-1 tabular-nums">
            <div>
              <dt className="text-[var(--text-secondary)]">Sandbox Revision</dt>
              <dd className="font-semibold text-[var(--text-primary)]">rev {d.sandbox_revision}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-secondary)]">Last Sync Latency</dt>
              <dd className="font-semibold text-[var(--text-primary)]">{d.index_sync.last_sync_duration_ms} ms</dd>
            </div>
            <div>
              <dt className="text-[var(--text-secondary)]">FTS5 Records</dt>
              <dd className="font-semibold text-[var(--text-primary)]">
                {d.index_sync.fts5_product_count.toLocaleString("en-IN")} ({d.index_sync.fts5_current ? "current" : "stale"})
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-secondary)]">FAISS Vectors</dt>
              <dd className="font-semibold text-[var(--text-primary)]">
                {d.index_sync.faiss_vector_count.toLocaleString("en-IN")} ({d.index_sync.faiss_current ? "current" : "stale"})
              </dd>
            </div>
          </dl>

          <div className="min-w-0 pt-1">
            <p className="text-[var(--text-secondary)]">Content Fingerprint</p>
            <p className="mt-0.5 font-mono-code text-[11px] truncate text-[var(--text-primary)]" title={d.sandbox_fingerprint}>
              {d.sandbox_fingerprint || "—"}
            </p>
          </div>
          {d.index_sync.last_error && (
            <p className="rounded-lg bg-[var(--danger-bg)] p-2 text-[var(--danger)]">{d.index_sync.last_error}</p>
          )}
          <div className="pt-1 flex items-center justify-between text-[var(--text-secondary)]">
            <span>Sandbox conversations: {d.sandbox_conversations_count}</span>
            <Link to="/admin/settings" className="text-[var(--accent)] hover:underline">
              Index & Reset Controls →
            </Link>
          </div>
        </section>

        <section className="min-w-0 lg:col-span-7 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="rc-card-heading text-[var(--text-primary)] flex items-center gap-2">
              <Layers className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
              Category Distribution
            </h2>
            <span className="text-xs text-[var(--text-secondary)]">{d.category_distribution.length} categories</span>
          </div>
          <div className="h-64 w-full min-w-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 6, right: 8, left: -12, bottom: 24 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="name" tick={{ fontSize: 10, fill: "var(--text-secondary)" }} angle={-18} textAnchor="end" interval={0} height={46} />
                <YAxis tick={{ fontSize: 11, fill: "var(--text-secondary)" }} />
                <Tooltip
                  contentStyle={{
                    background: "var(--bg-card)",
                    borderColor: "var(--border-strong)",
                    fontSize: "12px",
                  }}
                />
                <Bar dataKey="InStock" stackId="s" fill="#047857" name="In Stock" />
                <Bar dataKey="LowStock" stackId="s" fill="#B45309" name="Low Stock" />
                <Bar dataKey="OutOfStock" stackId="s" fill="#B91C1C" name="Out of Stock" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      {/* Recently Modified Products & Recent Activity */}
      <div className="grid gap-6 lg:grid-cols-2">
        <section className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="rc-card-heading text-[var(--text-primary)] flex items-center gap-2">
              <Package className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
              Recently Modified Products
            </h2>
            <Link to="/admin/catalogue" className="text-xs text-[var(--accent)] hover:underline">
              Browse all →
            </Link>
          </div>
          {d.recently_modified.length === 0 ? (
            <p className="text-xs text-[var(--text-secondary)] py-4">
              No product mutations recorded yet in this sandbox session.
            </p>
          ) : (
            <div className="divide-y divide-[var(--border)] text-xs">
              {d.recently_modified.map((entry) => {
                const snap = entry.updated_value ?? entry.previous_value;
                const price = typeof snap?.price_inr === "number" ? formatInr(snap.price_inr) : null;
                return (
                  <div key={entry.audit_id} className="flex items-center justify-between gap-3 py-2.5">
                    <div className="min-w-0">
                      <p className="font-medium text-[var(--text-primary)] truncate">
                        {String(snap?.title ?? entry.product_id)}
                      </p>
                      <p className="font-mono-code text-[11px] text-[var(--text-secondary)]">
                        {entry.product_id} · {entry.action} · rev {entry.dataset_revision}
                      </p>
                    </div>
                    <div className="text-right shrink-0">
                      {price && <p className="font-semibold tabular-nums">{price}</p>}
                      {entry.action !== "DELETE" && entry.product_id && (
                        <Link
                          to={`/admin/products/${encodeURIComponent(entry.product_id)}/edit`}
                          className="text-[var(--accent)] hover:underline"
                        >
                          Edit
                        </Link>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className="min-w-0 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="rc-card-heading text-[var(--text-primary)] flex items-center gap-2">
              <Activity className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
              Recent Administrative Activity
            </h2>
            <Link to="/admin/audit" className="text-xs text-[var(--accent)] hover:underline">
              Full audit log →
            </Link>
          </div>
          {d.recent_activity.length === 0 ? (
            <p className="text-xs text-[var(--text-secondary)] py-4">No administrative actions recorded yet.</p>
          ) : (
            <div className="divide-y divide-[var(--border)] text-xs">
              {d.recent_activity.map((entry) => (
                <div key={entry.audit_id} className="flex items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <span className="font-mono-code font-semibold text-[var(--text-primary)]">{entry.action}</span>
                    {entry.product_id && (
                      <span className="ml-2 font-mono-code text-[var(--accent)]">{entry.product_id}</span>
                    )}
                    <p className="text-[11px] text-[var(--text-secondary)]">
                      by {entry.admin_username} · rev {entry.dataset_revision}
                    </p>
                  </div>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
                      entry.sync_status === "ready"
                        ? "bg-[var(--verified-bg)] text-[var(--verified)]"
                        : "bg-[var(--danger-bg)] text-[var(--danger)]"
                    }`}
                  >
                    {entry.sync_status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
