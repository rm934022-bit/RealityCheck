import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquareWarning, PackagePlus, Search, ThumbsDown, ThumbsUp } from "lucide-react";
import { api } from "@/api/client";
import type { FeedbackCategory, FeedbackRecord, FeedbackSentiment, FeedbackStatus } from "@/api/types";
import { useUIStore } from "@/store/useUIStore";

const STATUS_OPTIONS: FeedbackStatus[] = ["Pending", "Under Review", "Resolved", "Rejected"];
const CATEGORY_LABELS: Record<FeedbackCategory, string> = {
  missing_product: "Missing Product Request",
  incorrect_info: "Incorrect Information",
  irrelevant_recommendation: "Irrelevant Recommendation",
  incorrect_price: "Incorrect Price",
  incorrect_policy: "Incorrect Policy Info",
  other: "Other",
};

function statusToneClass(st: FeedbackStatus): string {
  switch (st) {
    case "Resolved":
      return "border-[var(--verified)]/30 bg-[var(--verified-bg)] text-[var(--verified)]";
    case "Under Review":
      return "border-[var(--accent)]/35 bg-[var(--accent-subtle)] text-[var(--accent)]";
    case "Rejected":
      return "border-[var(--danger)]/35 bg-[var(--danger-bg)] text-[var(--danger)]";
    default:
      return "border-[var(--warning)]/35 bg-[var(--warning-bg)] text-[var(--warning)]";
  }
}

export default function AdminFeedbackPage() {
  const qc = useQueryClient();
  const { showToast } = useUIStore();

  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | FeedbackStatus>("");
  const [categoryFilter, setCategoryFilter] = useState<"" | FeedbackCategory>("");
  const [sentimentFilter, setSentimentFilter] = useState<"" | FeedbackSentiment>("");
  const [pageOffset, setPageOffset] = useState(0);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [editStatus, setEditStatus] = useState<FeedbackStatus>("Pending");
  const [editNotes, setEditNotes] = useState("");

  const summaryQ = useQuery({
    queryKey: ["admin-feedback-summary"],
    queryFn: ({ signal }) => api.admin.getFeedbackSummary(signal),
  });

  const listQ = useQuery({
    queryKey: ["admin-feedback-list", q, statusFilter, categoryFilter, sentimentFilter, pageOffset],
    queryFn: ({ signal }) =>
      api.admin.listFeedback(
        {
          limit: 20,
          offset: pageOffset,
          q: q.trim() || undefined,
          status: statusFilter || undefined,
          category: categoryFilter || undefined,
          sentiment: sentimentFilter || undefined,
        },
        signal,
      ),
  });

  const updateMut = useMutation({
    mutationFn: ({ id, status, notes }: { id: string; status: FeedbackStatus; notes: string }) =>
      api.admin.updateFeedbackStatus(id, { status, admin_notes: notes.trim() || null }),
    onSuccess: (updated) => {
      void qc.invalidateQueries({ queryKey: ["admin-feedback-summary"] });
      void qc.invalidateQueries({ queryKey: ["admin-feedback-list"] });
      void qc.invalidateQueries({ queryKey: ["admin-feedback-audit"] });
      setEditStatus(updated.status);
      setEditNotes(updated.admin_notes ?? "");
      showToast(`Feedback ${updated.feedback_id} updated to ${updated.status}`, "success");
    },
    onError: (err) => {
      showToast(err instanceof Error ? err.message : "Failed to update feedback status", "warning");
    },
  });

  const items = listQ.data?.items ?? [];
  const total = listQ.data?.total ?? 0;
  const activeItem: FeedbackRecord | null = items.find((x) => x.feedback_id === selectedId) ?? null;

  const handleSelectRow = (rec: FeedbackRecord) => {
    setSelectedId(rec.feedback_id);
    setEditStatus(rec.status);
    setEditNotes(rec.admin_notes ?? "");
  };

  const handleSave = (e: FormEvent) => {
    e.preventDefault();
    if (!activeItem) return;
    updateMut.mutate({ id: activeItem.feedback_id, status: editStatus, notes: editNotes });
  };

  const sum = summaryQ.data;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="rc-page-heading text-[var(--text-primary)]">Customer Feedback &amp; Product Requests</h1>
        <p className="mt-1 rc-supporting-text text-[var(--text-secondary)]">
          Dynamic shopper feedback, unavailable product requests, and answer-accuracy reports persisted in SQLite.
        </p>
      </div>

      {/* Summary Strip */}
      {sum && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
            <p className="text-xs text-[var(--text-secondary)]">Total Feedback</p>
            <p className="mt-1 font-display text-2xl font-bold tabular-nums">{sum.total_feedback}</p>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
            <p className="text-xs text-[var(--text-secondary)] flex items-center gap-1">
              <ThumbsUp className="h-3.5 w-3.5 text-[var(--verified)]" /> Positive vs Negative
            </p>
            <p className="mt-1 font-display text-xl font-bold tabular-nums">
              <span className="text-[var(--verified)]">{sum.positive_count}</span>
              {" / "}
              <span className="text-[var(--danger)]">{sum.negative_count}</span>
            </p>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
            <p className="text-xs text-[var(--text-secondary)] flex items-center gap-1">
              <PackagePlus className="h-3.5 w-3.5 text-[var(--accent)]" /> Missing Product Requests
            </p>
            <p className="mt-1 font-display text-2xl font-bold tabular-nums text-[var(--accent)]">
              {sum.missing_product_count}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
            <p className="text-xs text-[var(--text-secondary)] flex items-center gap-1">
              <MessageSquareWarning className="h-3.5 w-3.5 text-[var(--warning)]" /> Incorrect-Answer Reports
            </p>
            <p className="mt-1 font-display text-2xl font-bold tabular-nums text-[var(--warning)]">
              {sum.incorrect_answer_count}
            </p>
          </div>
          <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
            <p className="text-xs text-[var(--text-secondary)]">Pending vs Resolved</p>
            <p className="mt-1 font-display text-xl font-bold tabular-nums">
              <span className="text-[var(--warning)]">{sum.pending_count + sum.under_review_count}</span>
              {" / "}
              <span className="text-[var(--verified)]">{sum.resolved_count}</span>
            </p>
          </div>
        </div>
      )}

      {/* Frequently Requested Unavailable Products */}
      {sum && sum.top_missing_products.length > 0 && (
        <section className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 space-y-3">
          <h2 className="rc-card-heading text-[var(--text-primary)] text-sm">
            Frequently Requested Unavailable Products
          </h2>
          <div className="flex flex-wrap gap-2">
            {sum.top_missing_products.map((m) => (
              <button
                key={m.requested_term}
                type="button"
                onClick={() => {
                  setQ(m.requested_term);
                  setCategoryFilter("missing_product");
                  setPageOffset(0);
                }}
                className="rc-pressable inline-flex items-center gap-2 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-xs hover:border-[var(--accent)]"
              >
                <span className="font-medium text-[var(--text-primary)]">{m.requested_term}</span>
                <span className="rounded bg-[var(--accent-subtle)] px-1.5 py-0.5 font-mono-code text-[11px] text-[var(--accent)]">
                  {m.request_count} req
                </span>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* Search & Filters */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            type="search"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPageOffset(0);
            }}
            placeholder="Search user query, requested product, SKU, or ID…"
            aria-label="Search customer feedback"
            className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] pl-8 pr-3 py-1.5 text-xs"
          />
        </div>
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value as "" | FeedbackStatus);
            setPageOffset(0);
          }}
          className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-xs"
        >
          <option value="">All Statuses</option>
          {STATUS_OPTIONS.map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by category"
          value={categoryFilter}
          onChange={(e) => {
            setCategoryFilter(e.target.value as "" | FeedbackCategory);
            setPageOffset(0);
          }}
          className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-xs"
        >
          <option value="">All Categories</option>
          {Object.entries(CATEGORY_LABELS).map(([k, lbl]) => (
            <option key={k} value={k}>
              {lbl}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by sentiment"
          value={sentimentFilter}
          onChange={(e) => {
            setSentimentFilter(e.target.value as "" | FeedbackSentiment);
            setPageOffset(0);
          }}
          className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-1.5 text-xs"
        >
          <option value="">All Sentiments</option>
          <option value="positive">Positive</option>
          <option value="negative">Negative</option>
        </select>
      </div>

      {/* Table + Inspector Split */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="min-w-0 lg:col-span-7 space-y-3">
          {items.length === 0 ? (
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-8 text-center text-xs text-[var(--text-secondary)]">
              {listQ.isLoading
                ? "Loading persisted feedback…"
                : "No customer feedback matches these filters yet."}
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-[var(--border)] bg-[var(--bg-card)]">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border)] bg-[var(--bg-secondary)]/50 text-[var(--text-secondary)]">
                  <tr>
                    <th className="px-3.5 py-2.5 font-medium">Query / Request</th>
                    <th className="px-3.5 py-2.5 font-medium">Category</th>
                    <th className="px-3.5 py-2.5 font-medium">Status</th>
                    <th className="px-3.5 py-2.5 font-medium">Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {items.map((item) => {
                    const isSel = activeItem?.feedback_id === item.feedback_id;
                    return (
                      <tr
                        key={item.feedback_id}
                        onClick={() => handleSelectRow(item)}
                        className={`cursor-pointer transition-colors ${
                          isSel ? "bg-[var(--accent-subtle)]/60" : "hover:bg-[var(--bg-secondary)]/40"
                        }`}
                      >
                        <td className="px-3.5 py-3">
                          <div className="flex items-center gap-1.5">
                            {item.sentiment === "positive" ? (
                              <ThumbsUp className="h-3.5 w-3.5 shrink-0 text-[var(--verified)]" />
                            ) : (
                              <ThumbsDown className="h-3.5 w-3.5 shrink-0 text-[var(--danger)]" />
                            )}
                            <span className="font-medium text-[var(--text-primary)] line-clamp-1">
                              {item.requested_product_term || item.user_query}
                            </span>
                          </div>
                          <p className="mt-0.5 text-[11px] text-[var(--text-muted)] line-clamp-1">
                            {item.feedback_id} · Query: {item.user_query}
                          </p>
                        </td>
                        <td className="px-3.5 py-3 text-[var(--text-secondary)]">
                          {CATEGORY_LABELS[item.category]}
                        </td>
                        <td className="px-3.5 py-3">
                          <span
                            className={`inline-flex rounded-md border px-2 py-0.5 text-[11px] font-medium ${statusToneClass(
                              item.status,
                            )}`}
                          >
                            {item.status}
                          </span>
                        </td>
                        <td className="px-3.5 py-3 text-[11px] text-[var(--text-muted)] whitespace-nowrap">
                          {new Date(item.created_at_utc).toLocaleDateString()}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {total > 20 && (
            <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
              <span>
                Showing {pageOffset + 1}–{Math.min(pageOffset + items.length, total)} of {total}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={pageOffset === 0}
                  onClick={() => setPageOffset((p) => Math.max(0, p - 20))}
                  className="rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 py-1 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={!listQ.data?.has_more}
                  onClick={() => setPageOffset((p) => p + 20)}
                  className="rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 py-1 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Detail & Status Management Panel */}
        <aside className="min-w-0 lg:col-span-5">
          {!activeItem ? (
            <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-6 text-center text-xs text-[var(--text-secondary)]">
              Select a feedback item to inspect full conversation context, citations, and manage status.
            </div>
          ) : (
            <form
              onSubmit={handleSave}
              className="rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] p-5 shadow-[var(--shadow-subtle)] space-y-4 text-xs"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="font-mono-code text-[11px] text-[var(--text-muted)]">
                    {activeItem.feedback_id}
                  </span>
                  <h2 className="mt-0.5 text-sm font-semibold text-[var(--text-primary)]">
                    {CATEGORY_LABELS[activeItem.category]}
                  </h2>
                </div>
                <span
                  className={`inline-flex rounded-md border px-2 py-0.5 text-[11px] font-medium ${statusToneClass(
                    activeItem.status,
                  )}`}
                >
                  {activeItem.status}
                </span>
              </div>

              <div className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--bg-main)] p-3 break-words">
                <p>
                  <span className="text-[var(--text-muted)]">Shopper Query:</span>{" "}
                  <strong className="text-[var(--text-primary)]">{activeItem.user_query}</strong>
                </p>
                {activeItem.requested_product_term && (
                  <p>
                    <span className="text-[var(--text-muted)]">Requested Product:</span>{" "}
                    <strong className="text-[var(--accent)]">{activeItem.requested_product_term}</strong>
                  </p>
                )}
                {activeItem.comment && (
                  <p>
                    <span className="text-[var(--text-muted)]">Customer Comment:</span> {activeItem.comment}
                  </p>
                )}
                <p className="text-[11px] text-[var(--text-secondary)]">
                  <span className="text-[var(--text-muted)]">Assistant Action:</span> {activeItem.assistant_action}{" "}
                  {activeItem.reason_code ? `(${activeItem.reason_code})` : ""}
                </p>
                {activeItem.assistant_answer_excerpt && (
                  <p className="text-[11px] text-[var(--text-secondary)] line-clamp-3">
                    {activeItem.assistant_answer_excerpt}
                  </p>
                )}
                <p className="text-[11px] text-[var(--text-muted)] font-mono-code">
                  Conv: {activeItem.conversation_id} · Msg: {activeItem.message_id}
                </p>
                {activeItem.cited_product_ids.length > 0 && (
                  <p className="text-[11px] text-[var(--text-secondary)] font-mono-code">
                    Cited SKUs: {activeItem.cited_product_ids.join(", ")}
                  </p>
                )}
                {activeItem.cited_policy_sections.length > 0 && (
                  <p className="text-[11px] text-[var(--text-secondary)] font-mono-code">
                    Cited Policies: {activeItem.cited_policy_sections.join(", ")}
                  </p>
                )}
              </div>

              <label className="block space-y-1">
                <span className="block font-medium text-[var(--text-secondary)]">Workflow Status</span>
                <select
                  value={editStatus}
                  onChange={(e) => setEditStatus(e.target.value as FeedbackStatus)}
                  aria-label="Update feedback status"
                  className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs text-[var(--text-primary)]"
                >
                  {STATUS_OPTIONS.map((st) => (
                    <option key={st} value={st}>
                      {st}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block space-y-1">
                <span className="block font-medium text-[var(--text-secondary)]">Administrator Notes</span>
                <textarea
                  rows={3}
                  maxLength={2000}
                  value={editNotes}
                  onChange={(e) => setEditNotes(e.target.value)}
                  placeholder="Record triage notes, vendor sourcing status, or resolution…"
                  className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-xs text-[var(--text-primary)]"
                />
              </label>

              <button
                type="submit"
                disabled={updateMut.isPending}
                className="rc-pressable w-full rounded-xl bg-[var(--accent)] px-4 py-2 text-xs font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
              >
                {updateMut.isPending ? "Saving Changes…" : "Save Feedback Decision"}
              </button>
            </form>
          )}
        </aside>
      </div>
    </div>
  );
}
