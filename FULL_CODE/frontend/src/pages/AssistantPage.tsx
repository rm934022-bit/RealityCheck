import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import {
  FileText,
  MessageSquarePlus,
  PanelLeft,
  PanelRight,
  RotateCcw,
  Send,
  Square,
  Trash2,
} from "lucide-react";
import { api, ApiError } from "@/api/client";
import type { AssistantTurnResult, FinalAction, VerificationDiagnostics } from "@/api/types";
import { EvidenceInspector, type InspectedMessage } from "@/components/EvidenceInspector";
import { FactGateBadge } from "@/components/FactGateBadge";
import { useUIStore } from "@/store/useUIStore";

interface ChatTurnItem {
  turn: number;
  userQuery: string;
  response: AssistantTurnResult["response"];
  diagnostics?: AssistantTurnResult["diagnostics"];
  verification?: VerificationDiagnostics | null;
  pendingClarification?: AssistantTurnResult["state"]["pending_clarification"];
}

const SUGGESTED_PROMPTS = [
  { label: "Discovery", query: "Show in stock Wireless Earbuds under ₹2,000" },
  { label: "Hinglish", query: "Sabse sasta yoga mat dikhao jo stock me ho" },
  { label: "Comparison", query: "Which is cheaper, SKU-JRA5EIMA or SKU-PUNR8JFD?" },
  { label: "Policy", query: "Cash on delivery kitne rupaye tak available hai?" },
];

export default function AssistantPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const {
    sessions,
    activeConversationId,
    upsertSession,
    removeSession,
    setActiveConversationId,
    sidebarOpen,
    setSidebarOpen,
    inspectorOpen,
    setInspectorOpen,
  } = useUIStore();

  const [messages, setMessages] = useState<ChatTurnItem[]>([]);
  const [selectedTurn, setSelectedTurn] = useState<InspectedMessage | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<{ kind: "product" | "policy"; id: string } | null>(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lastFailedQuery, setLastFailedQuery] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const consumedUrlQueryRef = useRef<string | null>(null);
  const skipHistoryFetchForCidRef = useRef<string | null>(null);

  const activeSession = sessions.find((s) => s.conversationId === activeConversationId) ?? null;

  // Load persisted messages when switching to an existing saved session or reloading
  useEffect(() => {
    if (!activeSession) {
      setMessages([]);
      setSelectedTurn(null);
      return;
    }
    if (skipHistoryFetchForCidRef.current === activeSession.conversationId) {
      skipHistoryFetchForCidRef.current = null;
      return;
    }
    const ctrl = new AbortController();
    api
      .getConversationMessages(activeSession.conversationId, activeSession.sessionToken, ctrl.signal)
      .then((res) => {
        setMessages((prev) => {
          const prevByQid = new Map(prev.map((p) => [p.response.question_id, p]));
          const mapped: ChatTurnItem[] = res.messages.map((m) => {
            const existing = prevByQid.get(m.question_id);
            return {
              turn: m.turn,
              userQuery: m.user_query,
              response: {
                question_id: m.question_id,
                action: m.action,
                answer_text: m.answer_text,
                cited_product_ids: m.cited_product_ids,
                cited_policy_sections: m.cited_policy_sections,
                stated_prices: m.stated_prices,
                stated_facts: m.stated_facts,
                latency_ms: m.latency_ms,
                tokens_in: m.tokens_in,
                tokens_out: m.tokens_out,
              },
              diagnostics: existing?.diagnostics,
              verification: existing?.diagnostics?.verification ?? existing?.verification ?? m.verification ?? null,
              pendingClarification: existing?.pendingClarification,
            };
          });
          if (mapped.length > 0) {
            const last = mapped[mapped.length - 1];
            setSelectedTurn((cur) =>
              cur?.response.question_id === last.response.question_id
                ? {
                    response: last.response,
                    diagnostics: cur.diagnostics ?? last.diagnostics,
                    verification: cur.verification ?? last.verification,
                  }
                : {
                    response: last.response,
                    diagnostics: last.diagnostics,
                    verification: last.verification,
                  },
            );
          }
          return mapped;
        });
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (err instanceof ApiError && err.status === 404) {
          removeSession(activeSession.conversationId);
        }
      });
    return () => ctrl.abort();
  }, [activeSession?.conversationId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const sendQuery = async (rawText: string, forceNewConversation = false) => {
    const query = rawText.trim();
    if (!query || loading) return;

    setErrorMsg(null);
    setLastFailedQuery(null);
    setLoading(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    try {
      let cid = forceNewConversation ? undefined : activeSession?.conversationId;
      let tok = forceNewConversation ? undefined : activeSession?.sessionToken;
      let nextTurn = forceNewConversation ? 1 : messages.length + 1;

      if (!cid || !tok) {
        const created = await api.createConversation();
        cid = created.conversation_id;
        tok = created.session_token;
        nextTurn = 1;
        setMessages([]);
      }

      const res = await api.sendChatTurn(
        { query, conversation_id: cid, turn: nextTurn },
        tok,
        ctrl.signal,
      );

      skipHistoryFetchForCidRef.current = res.conversation_id;
      upsertSession({
        conversationId: res.conversation_id,
        sessionToken: tok,
        title: messages.length === 0 || forceNewConversation ? query.slice(0, 44) : activeSession?.title || query.slice(0, 44),
        updatedAt: new Date().toISOString(),
      });

      const item: ChatTurnItem = {
        turn: res.turn,
        userQuery: query,
        response: res.response,
        diagnostics: res.diagnostics,
        verification: res.diagnostics.verification,
        pendingClarification: res.state.pending_clarification,
      };
      setMessages((prev) => (forceNewConversation ? [item] : [...prev, item]));
      setSelectedTurn({
        response: res.response,
        diagnostics: res.diagnostics,
        verification: res.diagnostics.verification,
      });
      setSelectedCitation(null);
      setInput("");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        setErrorMsg("Request cancelled.");
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Unable to reach assistant backend.");
        setLastFailedQuery(query);
      }
    } finally {
      setLoading(false);
      abortRef.current = null;
    }
  };

  // Handle ?q=... launched from Homepage, ProductCard, or Policies
  useEffect(() => {
    const qParam = searchParams.get("q");
    if (qParam && consumedUrlQueryRef.current !== qParam) {
      consumedUrlQueryRef.current = qParam;
      setSearchParams({}, { replace: true });
      void sendQuery(qParam, true);
    }
  }, [searchParams]);

  const handleNewConversation = () => {
    setActiveConversationId(null);
    setMessages([]);
    setSelectedTurn(null);
    setErrorMsg(null);
  };

  const handleDeleteSession = async (cid: string, tok: string) => {
    try {
      await api.deleteConversation(cid, tok);
    } catch {
      // Ignore if already deleted on backend
    }
    removeSession(cid);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void sendQuery(input);
    }
  };

  const actionLabel = (action: FinalAction) => {
    if (action === "answer") return "Answer";
    if (action === "clarify") return "Clarification";
    return "Refusal";
  };

  return (
    <div className="mx-auto flex h-[calc(100vh-4rem)] max-w-7xl overflow-hidden border-x border-[var(--border)]">
      {/* Left Conversation Sidebar */}
      {sidebarOpen && (
        <aside
          className="w-64 shrink-0 border-r border-[var(--border)] bg-[var(--bg-secondary)] flex flex-col"
          aria-label="Conversation history"
        >
          <div className="flex items-center justify-between border-b border-[var(--border)] p-3">
            <button
              type="button"
              onClick={handleNewConversation}
              className="inline-flex flex-1 items-center justify-center gap-2 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-2 text-xs font-medium hover:border-[var(--accent)]"
            >
              <MessageSquarePlus className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
              New conversation
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-2 space-y-1">
            {sessions.length === 0 ? (
              <p className="p-3 text-xs text-[var(--text-muted)]">No saved conversations yet.</p>
            ) : (
              sessions.map((s) => {
                const isActive = s.conversationId === activeConversationId;
                return (
                  <div
                    key={s.conversationId}
                    className={`group flex items-center justify-between rounded-lg px-2.5 py-2 text-xs ${
                      isActive
                        ? "bg-[var(--bg-card)] border border-[var(--border-strong)] font-medium"
                        : "hover:bg-[var(--bg-card)]/60 text-[var(--text-secondary)]"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => setActiveConversationId(s.conversationId)}
                      className="min-w-0 flex-1 truncate text-left"
                    >
                      {s.title}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteSession(s.conversationId, s.sessionToken)}
                      className="ml-1 rounded p-1 text-[var(--text-muted)] hover:text-[var(--danger)]"
                      aria-label={`Delete conversation ${s.title}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </aside>
      )}

      {/* Centre Chat Area */}
      <section className="flex min-w-0 flex-1 flex-col bg-[var(--bg-main)]" aria-label="Shopping assistant chat">
        <div className="flex items-center justify-between border-b border-[var(--border)] px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSidebarOpen(!sidebarOpen)}
              className="rounded-md border border-[var(--border)] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
              aria-label="Toggle conversation sidebar"
            >
              <PanelLeft className="h-4 w-4" />
            </button>
            <span className="font-display text-sm font-semibold">Shopping Assistant</span>
            {activeSession && (
              <span className="hidden sm:inline font-mono-code text-[11px] text-[var(--text-muted)]">
                {activeSession.conversationId}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setInspectorOpen(!inspectorOpen)}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] px-2.5 py-1 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
            aria-label="Toggle evidence inspector"
          >
            <PanelRight className="h-4 w-4" />
            <span className="hidden sm:inline">Evidence</span>
          </button>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-4 py-6 sm:px-6" aria-live="polite">
          {messages.length === 0 ? (
            <div className="mx-auto max-w-2xl py-10 space-y-6">
              <div>
                <h1 className="font-display text-2xl font-bold sm:text-3xl">What are you looking for?</h1>
                <p className="mt-1.5 text-sm text-[var(--text-secondary)]">
                  Ask in English or Hinglish. Every product price, attribute, and store policy claim is verified by
                  FactGate.
                </p>
              </div>
              <div className="grid gap-2.5 sm:grid-cols-2">
                {SUGGESTED_PROMPTS.map((sp) => (
                  <button
                    key={sp.query}
                    type="button"
                    onClick={() => void sendQuery(sp.query)}
                    className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-3.5 text-left hover:border-[var(--accent)]"
                  >
                    <span className="font-mono-code text-[10px] uppercase tracking-wider text-[var(--accent)]">
                      {sp.label}
                    </span>
                    <p className="mt-1 text-sm font-medium text-[var(--text-primary)]">{sp.query}</p>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-6">
              {messages.map((m) => (
                <div key={`${m.turn}-${m.response.question_id}`} className="space-y-3">
                  {/* User Bubble */}
                  <div className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-4 py-2.5 text-sm">
                      {m.userQuery}
                    </div>
                  </div>

                  {/* Assistant Grounded Response */}
                  <div
                    onClick={() => {
                      setSelectedTurn({
                        response: m.response,
                        diagnostics: m.diagnostics,
                        verification: m.verification,
                      });
                      setSelectedCitation(null);
                    }}
                    className={`cursor-pointer rounded-2xl border bg-[var(--bg-card)] p-4 transition-colors ${
                      selectedTurn?.response.question_id === m.response.question_id
                        ? "border-[var(--accent)]"
                        : "border-[var(--border)] hover:border-[var(--border-strong)]"
                    }`}
                  >
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <span className="font-mono-code text-[11px] uppercase text-[var(--text-secondary)]">
                          {actionLabel(m.response.action)}
                        </span>
                        <FactGateBadge
                          verification={m.diagnostics?.verification ?? m.verification ?? null}
                          status={m.diagnostics?.verification.release_status ?? m.verification?.release_status ?? "UNAVAILABLE"}
                          compact
                        />
                      </div>
                      <span className="font-mono-code text-[11px] tabular-nums text-[var(--text-muted)]">
                        {m.response.latency_ms} ms
                      </span>
                    </div>

                    <p className="whitespace-pre-wrap text-sm leading-relaxed text-[var(--text-primary)]">
                      {m.response.answer_text}
                    </p>

                    {/* Clarification interactive option buttons when backend supplies candidates */}
                    {m.response.action === "clarify" && m.pendingClarification?.options && m.pendingClarification.options.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {m.pendingClarification.options.map((opt) => (
                          <button
                            key={opt.product_id}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              void sendQuery(opt.product_id);
                            }}
                            className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-3 py-1.5 text-xs font-medium hover:border-[var(--accent)]"
                          >
                            {opt.product_id} · ₹{opt.price_inr}
                          </button>
                        ))}
                      </div>
                    )}

                    {/* Citations row */}
                    {(m.response.cited_product_ids.length > 0 || m.response.cited_policy_sections.length > 0) && (
                      <div className="mt-3 flex flex-wrap gap-1.5 border-t border-[var(--border)] pt-2.5">
                        {m.response.cited_product_ids.map((pid) => (
                          <button
                            key={pid}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedTurn({
                                response: m.response,
                                diagnostics: m.diagnostics,
                                verification: m.verification,
                              });
                              setSelectedCitation({ kind: "product", id: pid });
                              setInspectorOpen(true);
                            }}
                            className="rounded border border-[var(--border)] bg-[var(--bg-secondary)] px-2 py-0.5 font-mono-code text-[11px] text-[var(--accent)] hover:border-[var(--accent)]"
                          >
                            {pid}
                          </button>
                        ))}
                        {m.response.cited_policy_sections.map((sec) => (
                          <button
                            key={sec}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedTurn({
                                response: m.response,
                                diagnostics: m.diagnostics,
                                verification: m.verification,
                              });
                              setSelectedCitation({ kind: "policy", id: sec });
                              setInspectorOpen(true);
                            }}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--bg-secondary)] px-2 py-0.5 font-mono-code text-[11px] text-[var(--text-primary)] hover:border-[var(--accent)]"
                          >
                            <FileText className="h-3 w-3" aria-hidden="true" />
                            Policy {sec}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {loading && (
                <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-4 py-3 text-xs text-[var(--text-secondary)]">
                  Retrieving evidence and verifying with FactGate…
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="border-t border-[var(--border)] bg-[var(--bg-card)] p-3 sm:p-4">
          {errorMsg && (
            <div className="mb-2 flex items-center justify-between rounded-lg border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-3 py-2 text-xs text-[var(--danger)]">
              <span>{errorMsg}</span>
              {lastFailedQuery && (
                <button
                  type="button"
                  onClick={() => void sendQuery(lastFailedQuery)}
                  className="inline-flex items-center gap-1 font-medium underline"
                >
                  <RotateCcw className="h-3 w-3" /> Retry
                </button>
              )}
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendQuery(input);
            }}
            className="mx-auto flex max-w-3xl items-end gap-2"
          >
            <label htmlFor="chat-composer" className="sr-only">
              Message RealityCheck
            </label>
            <textarea
              id="chat-composer"
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              maxLength={1000}
              placeholder="Ask about products, prices, attributes, comparisons, or store policies… (Enter to send, Shift+Enter for newline)"
              className="min-h-[44px] flex-1 resize-none rounded-lg border border-[var(--border-strong)] bg-[var(--bg-main)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
            />
            {loading ? (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="inline-flex h-11 items-center gap-1.5 rounded-lg border border-[var(--danger)]/40 bg-[var(--danger-bg)] px-4 text-xs font-medium text-[var(--danger)]"
                aria-label="Cancel request"
              >
                <Square className="h-3.5 w-3.5" />
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                className="inline-flex h-11 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-4 text-xs font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-40"
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                Send
              </button>
            )}
          </form>
        </div>
      </section>

      {/* Right Evidence Inspector (Desktop side panel + Mobile/Tablet overlay drawer) */}
      {inspectorOpen && (
        <>
          <aside
            className="hidden md:block w-80 shrink-0 border-l border-[var(--border)] bg-[var(--bg-secondary)]"
            aria-label="Evidence inspector"
          >
            <EvidenceInspector
              selected={selectedTurn}
              initialCitation={selectedCitation}
              onClose={() => setInspectorOpen(false)}
            />
          </aside>
          <div className="fixed inset-0 z-50 flex justify-end bg-black/40 md:hidden" role="dialog" aria-label="Evidence inspector drawer">
            <div className="h-full w-full max-w-sm bg-[var(--bg-secondary)] shadow-xl">
              <EvidenceInspector
                selected={selectedTurn}
                initialCitation={selectedCitation}
                onClose={() => setInspectorOpen(false)}
              />
            </div>
          </div>
        </>
      )}
    </div>
  );
}
