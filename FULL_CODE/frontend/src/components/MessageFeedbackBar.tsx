import { useState, type FormEvent } from "react";
import { CheckCircle2, PackagePlus, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { ApiError, api } from "@/api/client";
import type {
  FeedbackCategory,
  FeedbackCreatePayload,
  FeedbackSessionItem,
  FinalAction,
} from "@/api/types";
import { useUIStore } from "@/store/useUIStore";

const FEEDBACK_CATEGORIES: Array<{ value: FeedbackCategory; label: string }> = [
  { value: "missing_product", label: "Missing product / Request addition" },
  { value: "incorrect_info", label: "Incorrect information" },
  { value: "irrelevant_recommendation", label: "Irrelevant recommendation" },
  { value: "incorrect_price", label: "Incorrect price" },
  { value: "incorrect_policy", label: "Incorrect policy information" },
  { value: "other", label: "Other issue" },
];

interface MessageFeedbackBarProps {
  conversationId: string;
  sessionToken: string | null;
  messageId: string;
  questionId: string;
  userQuery: string;
  action: FinalAction;
  answerExcerpt: string;
  reasonCode: string | null;
  citedProductIds: string[];
  citedPolicySections: string[];
  absentProductTerm: string | null;
  isConversationalTurn?: boolean;
  existingFeedback: FeedbackSessionItem | null;
  onFeedbackSaved: (item: FeedbackSessionItem) => void;
}

export function MessageFeedbackBar({
  conversationId,
  sessionToken,
  messageId,
  questionId,
  userQuery,
  action,
  answerExcerpt,
  reasonCode,
  citedProductIds,
  citedPolicySections,
  absentProductTerm,
  isConversationalTurn = false,
  existingFeedback,
  onFeedbackSaved,
}: MessageFeedbackBarProps) {
  const { showToast } = useUIStore();
  const [formOpen, setFormOpen] = useState(false);
  const [category, setCategory] = useState<FeedbackCategory>(
    absentProductTerm || reasonCode === "UNSUPPORTED_CATEGORY" ? "missing_product" : "incorrect_info",
  );
  const [requestedTerm, setRequestedTerm] = useState<string>(absentProductTerm || userQuery);
  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const showRequestProductCta =
    !isConversationalTurn &&
    action === "refuse" &&
    (Boolean(absentProductTerm) || reasonCode === "UNSUPPORTED_CATEGORY");

  const persistFeedback = async (payload: FeedbackCreatePayload) => {
    if (submitting || existingFeedback) return;
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await api.submitFeedback(payload, sessionToken);
      if (res.persisted) {
        onFeedbackSaved({
          feedback_id: res.feedback.feedback_id,
          message_id: res.feedback.message_id,
          sentiment: res.feedback.sentiment,
          category: res.feedback.category,
          status: res.feedback.status,
          requested_product_term: res.feedback.requested_product_term,
          created_at_utc: res.feedback.created_at_utc,
        });
        setFormOpen(false);
        setComment("");
        showToast(
          payload.category === "missing_product"
            ? "Product request saved for admin review."
            : "Feedback saved. Thank you!",
          "success",
        );
      }
    } catch (err) {
      if (err instanceof ApiError && err.code === "DUPLICATE_FEEDBACK") {
        setErrorMsg("Feedback has already been submitted for this response.");
        setFormOpen(false);
      } else {
        setErrorMsg(
          err instanceof Error
            ? `Could not save feedback: ${err.message}`
            : "Could not reach feedback service. Please try again.",
        );
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleThumbsUp = () => {
    void persistFeedback({
      conversation_id: conversationId,
      message_id: messageId,
      question_id: questionId,
      user_query: userQuery,
      assistant_action: action,
      assistant_answer_excerpt: answerExcerpt.slice(0, 600),
      reason_code: reasonCode,
      cited_product_ids: citedProductIds,
      cited_policy_sections: citedPolicySections,
      sentiment: "positive",
      category: "other",
    });
  };

  const handleOpenForm = (presetCategory: FeedbackCategory) => {
    setErrorMsg(null);
    setCategory(presetCategory);
    if (presetCategory === "missing_product") {
      setRequestedTerm(absentProductTerm || userQuery);
    }
    setFormOpen(true);
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    void persistFeedback({
      conversation_id: conversationId,
      message_id: messageId,
      question_id: questionId,
      user_query: userQuery,
      assistant_action: action,
      assistant_answer_excerpt: answerExcerpt.slice(0, 600),
      reason_code: reasonCode,
      cited_product_ids: citedProductIds,
      cited_policy_sections: citedPolicySections,
      sentiment: "negative",
      category,
      requested_product_term: category === "missing_product" ? requestedTerm.trim() || userQuery : undefined,
      comment: comment.trim() || undefined,
    });
  };

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-1.5 text-xs text-[var(--text-secondary)]">
        {existingFeedback ? (
          <span
            className="inline-flex items-center gap-1 rounded-md border border-[var(--verified)]/30 bg-[var(--verified-bg)] px-2 py-0.5 text-[11px] font-medium text-[var(--verified)]"
            data-testid={`feedback-saved-${messageId}`}
          >
            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
            {existingFeedback.category === "missing_product"
              ? `Requested (${existingFeedback.status})`
              : existingFeedback.sentiment === "positive"
                ? "Marked helpful"
                : `Reported (${existingFeedback.status})`}
          </span>
        ) : (
          <>
            <button
              type="button"
              onClick={handleThumbsUp}
              disabled={submitting}
              aria-label="Helpful response"
              title="Helpful"
              className="rc-pressable inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)] disabled:opacity-50"
            >
              <ThumbsUp className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={() => handleOpenForm(showRequestProductCta ? "missing_product" : "incorrect_info")}
              disabled={submitting}
              aria-label="Report issue with response"
              title="Report an issue"
              className={`rc-pressable inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)] disabled:opacity-50 ${
                formOpen ? "bg-[var(--bg-secondary)] text-[var(--text-primary)]" : ""
              }`}
            >
              <ThumbsDown className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            {showRequestProductCta && (
              <button
                type="button"
                onClick={() => handleOpenForm("missing_product")}
                disabled={submitting}
                className="rc-pressable inline-flex items-center gap-1.5 rounded-lg border border-[var(--accent)]/40 bg-[var(--accent-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--accent)] hover:opacity-90 disabled:opacity-50"
              >
                <PackagePlus className="h-3.5 w-3.5" aria-hidden="true" />
                Request this product
              </button>
            )}
          </>
        )}
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-[var(--danger)]/35 bg-[var(--danger-bg)] px-3 py-2 text-xs text-[var(--danger)]"
        >
          {errorMsg}
        </div>
      )}

      {formOpen && !existingFeedback && (
        <form
          onSubmit={handleFormSubmit}
          className="rounded-xl border border-[var(--border-strong)] bg-[var(--bg-secondary)]/55 p-3.5 space-y-2.5 text-xs"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-[var(--text-primary)]">
              {category === "missing_product" ? "Request Unavailable Product" : "Report Response Feedback"}
            </span>
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              aria-label="Close feedback form"
              className="rounded-md p-1 text-[var(--text-muted)] hover:bg-[var(--bg-card)] hover:text-[var(--text-primary)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="grid gap-2 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="block text-[11px] font-medium text-[var(--text-secondary)]">Category</span>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value as FeedbackCategory)}
                aria-label="Feedback category"
                className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
              >
                {FEEDBACK_CATEGORIES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>

            {category === "missing_product" && (
              <label className="space-y-1">
                <span className="block text-[11px] font-medium text-[var(--text-secondary)]">
                  Product Requested
                </span>
                <input
                  type="text"
                  required
                  maxLength={120}
                  value={requestedTerm}
                  onChange={(e) => setRequestedTerm(e.target.value)}
                  placeholder="e.g. leather keychain"
                  className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
                />
              </label>
            )}
          </div>

          <label className="block space-y-1">
            <span className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Details (optional)
            </span>
            <textarea
              rows={2}
              maxLength={2000}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder={
                category === "missing_product"
                  ? "Any preferred material, brand, or budget range…"
                  : "Tell us what seemed inaccurate or unhelpful…"
              }
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
            />
          </label>

          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => setFormOpen(false)}
              className="rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rc-pressable rounded-lg bg-[var(--accent)] px-3.5 py-1.5 text-xs font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-50"
            >
              {submitting
                ? "Saving…"
                : category === "missing_product"
                  ? "Submit Product Request"
                  : "Submit Feedback"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
