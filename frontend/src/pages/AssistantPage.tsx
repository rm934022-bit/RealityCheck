import { FormEvent, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  CheckCircle2,
  Database,
  History,
  HelpCircle,
  PanelRightOpen,
  Plus,
  Send,
  Sliders,
  Trash2,
  X,
} from "lucide-react";
import {
  deleteConversation,
  fetchConversationDetail,
  fetchConversations,
  formatInr,
  sendChatMessage,
} from "../api/client";
import { EvidencePanel } from "../components/EvidencePanel";
import { ProductDetailModal } from "../components/ProductDetailModal";
import type {
  ChatResponse,
  ConstraintState,
  ConversationSummary,
} from "../types/api";

interface ThreadMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  response?: ChatResponse;
}

const STARTER_PROMPTS = [
  "Show me cotton shirts.",
  "Under ₹2,000.",
  "Only black ones.",
  "What's the price of the blue running shoe?",
  "Can I return this after 60 days?",
  "Do you sell iPhones?",
];

function constraintEntries(c: ConstraintState | null): { key: string; label: string }[] {
  if (!c) return [];
  const entries: { key: string; label: string }[] = [];
  if (c.category) entries.push({ key: "category", label: `Category: ${c.category}` });
  if (c.subcategory) entries.push({ key: "subcategory", label: `Type: ${c.subcategory}` });
  if (c.min_price_inr !== null)
    entries.push({ key: "min_price_inr", label: `Min: ${formatInr(c.min_price_inr)}` });
  if (c.max_price_inr !== null)
    entries.push({ key: "max_price_inr", label: `Budget: ≤ ${formatInr(c.max_price_inr)}` });
  if (c.color) entries.push({ key: "color", label: `Color: ${c.color}` });
  if (c.material) entries.push({ key: "material", label: `Material: ${c.material}` });
  if (c.brand) entries.push({ key: "brand", label: `Brand: ${c.brand}` });
  if (c.size) entries.push({ key: "size", label: `Size: ${c.size}` });
  if (c.min_rating !== null) entries.push({ key: "min_rating", label: `Rating: ≥ ${c.min_rating}` });
  if (c.in_stock_only) entries.push({ key: "in_stock_only", label: "In stock only" });
  return entries;
}

export function AssistantPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [constraints, setConstraints] = useState<ConstraintState | null>(null);
  const [messages, setMessages] = useState<ThreadMessage[]>([]);
  const [selectedResponse, setSelectedResponse] = useState<ChatResponse | null>(null);

  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [mobilePanel, setMobilePanel] = useState<"none" | "history" | "evidence">("none");
  const [selectedProductId, setSelectedProductId] = useState<string | null>(null);

  const scrollEndRef = useRef<HTMLDivElement | null>(null);
  const initialQueryFiredRef = useRef(false);

  const refreshHistory = async () => {
    try {
      const res = await fetchConversations();
      setConversations(res.conversations);
    } catch {
      // ignore initial history load error
    }
  };

  useEffect(() => {
    void refreshHistory();
  }, []);

  useEffect(() => {
    scrollEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  const handleSend = async (
    text: string,
    opts?: { reset_constraints?: boolean; remove_constraint_key?: string }
  ) => {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setError(null);
    setSending(true);

    const tempUserId = `user-${Date.now()}`;
    setMessages((prev) => [...prev, { id: tempUserId, role: "user", content: trimmed }]);
    setInput("");

    try {
      const res = await sendChatMessage({
        message: trimmed,
        conversation_id: conversationId,
        reset_constraints: opts?.reset_constraints,
        remove_constraint_key: opts?.remove_constraint_key,
      });
      setConversationId(res.conversation_id);
      setConstraints(res.active_constraints);
      setSelectedResponse(res);
      setMessages((prev) => [
        ...prev,
        {
          id: res.message_id,
          role: "assistant",
          content: res.answer_text,
          response: res,
        },
      ]);
      void refreshHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reach verification backend.");
    } finally {
      setSending(false);
    }
  };

  useEffect(() => {
    const initialQ = searchParams.get("q");
    if (initialQ && !initialQueryFiredRef.current) {
      initialQueryFiredRef.current = true;
      setSearchParams({}, { replace: true });
      void handleSend(initialQ);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const loadSession = async (cid: string) => {
    setError(null);
    try {
      const detail = await fetchConversationDetail(cid);
      setConversationId(detail.id);
      setConstraints(detail.constraints);
      const mapped: ThreadMessage[] = detail.messages.map((m) => ({
        id: m.id,
        role: m.role,
        content: m.content,
        response: m.payload || undefined,
      }));
      setMessages(mapped);
      const lastAssistant = [...mapped].reverse().find((m) => m.response);
      setSelectedResponse(lastAssistant?.response ?? null);
      setMobilePanel("none");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load conversation.");
    }
  };

  const startNewSession = () => {
    setConversationId(null);
    setConstraints(null);
    setMessages([]);
    setSelectedResponse(null);
    setError(null);
    setMobilePanel("none");
  };

  const removeSession = async (cid: string) => {
    await deleteConversation(cid);
    if (cid === conversationId) {
      startNewSession();
    }
    void refreshHistory();
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    void handleSend(input);
  };

  const activeChips = constraintEntries(constraints);

  const leftSidebarContent = (
    <div className="flex h-full flex-col divide-y divide-[#E5E5E0]">
      {/* Current Shopping Constraints */}
      <div className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#52525B]">
            <Sliders className="h-3.5 w-3.5 text-[#14452F]" />
            Active Constraints
          </h2>
          {activeChips.length > 0 && (
            <button
              type="button"
              onClick={() => void handleSend("Reset filters", { reset_constraints: true })}
              className="text-[11px] font-medium text-[#14452F] hover:underline"
            >
              Clear all
            </button>
          )}
        </div>

        {activeChips.length === 0 ? (
          <p className="text-xs text-[#71717A]">
            No locked filters yet. Constraints like category, budget, material, and color accumulate
            across turns.
          </p>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {activeChips.map((chip) => (
              <span
                key={chip.key}
                className="inline-flex items-center gap-1.5 rounded border border-[#14452F]/25 bg-[#EEF4F0] px-2.5 py-1 text-[11px] font-medium text-[#14452F]"
              >
                {chip.label}
                <button
                  type="button"
                  onClick={() =>
                    void handleSend(`Show results without ${chip.key}`, {
                      remove_constraint_key: chip.key,
                    })
                  }
                  aria-label={`Remove constraint ${chip.label}`}
                  className="hover:text-[#18181B]"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Conversation History */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[#52525B]">
            <History className="h-3.5 w-3.5" />
            Sessions
          </h2>
          <button
            type="button"
            onClick={startNewSession}
            className="inline-flex items-center gap-1 rounded border border-[#E5E5E0] bg-white px-2 py-1 text-[11px] font-medium text-[#18181B] hover:bg-[#F3F1EC]"
          >
            <Plus className="h-3 w-3" />
            New
          </button>
        </div>

        {conversations.length === 0 ? (
          <p className="text-xs text-[#71717A]">No prior sessions recorded.</p>
        ) : (
          <ul className="space-y-1">
            {conversations.map((conv) => (
              <li
                key={conv.id}
                className={`group flex items-center justify-between rounded-md border px-2.5 py-2 text-xs ${
                  conv.id === conversationId
                    ? "border-[#14452F]/40 bg-[#EEF4F0]/60 text-[#18181B]"
                    : "border-transparent hover:border-[#E5E5E0] hover:bg-white text-[#52525B]"
                }`}
              >
                <button
                  type="button"
                  onClick={() => void loadSession(conv.id)}
                  className="flex-1 truncate text-left font-medium"
                >
                  {conv.title}
                </button>
                <button
                  type="button"
                  onClick={() => void removeSession(conv.id)}
                  aria-label={`Delete conversation ${conv.title}`}
                  className="ml-2 opacity-60 hover:opacity-100 text-[#71717A] hover:text-[#991B1B]"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );

  return (
    <div className="mx-auto max-w-[1440px] border-x border-[#E5E5E0] bg-[#FAF9F6]">
      {/* Mobile Drawer Bar */}
      <div className="flex items-center justify-between border-b border-[#E5E5E0] bg-white px-4 py-2.5 lg:hidden">
        <button
          type="button"
          onClick={() => setMobilePanel((p) => (p === "history" ? "none" : "history"))}
          className="inline-flex items-center gap-1.5 rounded border border-[#E5E5E0] px-2.5 py-1.5 text-xs font-medium text-[#18181B]"
        >
          <Sliders className="h-3.5 w-3.5 text-[#14452F]" />
          Constraints ({activeChips.length})
        </button>

        <button
          type="button"
          onClick={() => setMobilePanel((p) => (p === "evidence" ? "none" : "evidence"))}
          className="inline-flex items-center gap-1.5 rounded border border-[#E5E5E0] px-2.5 py-1.5 text-xs font-medium text-[#18181B]"
        >
          <PanelRightOpen className="h-3.5 w-3.5 text-[#14452F]" />
          Evidence ({selectedResponse ? selectedResponse.products.length : 0})
        </button>
      </div>

      {/* Mobile Collapsible Drawers */}
      {mobilePanel === "history" && (
        <div className="border-b border-[#E5E5E0] bg-[#FAF9F6] max-h-80 overflow-y-auto lg:hidden">
          {leftSidebarContent}
        </div>
      )}
      {mobilePanel === "evidence" && (
        <div className="border-b border-[#E5E5E0] bg-[#FAF9F6] max-h-96 overflow-y-auto lg:hidden">
          <EvidencePanel response={selectedResponse} onSelectProduct={setSelectedProductId} />
        </div>
      )}

      {/* 3-Column Desktop Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 lg:h-[calc(100vh-8rem)] min-h-[calc(100vh-8rem)]">
        {/* Left: History & Constraints */}
        <aside className="hidden lg:block lg:col-span-3 border-r border-[#E5E5E0] bg-[#FAF9F6] lg:overflow-y-auto">
          {leftSidebarContent}
        </aside>

        {/* Centre: Conversational Assistant */}
        <section className="lg:col-span-5 flex flex-col bg-white border-r border-[#E5E5E0] lg:h-full lg:overflow-hidden">
          <div className="flex items-center justify-between border-b border-[#E5E5E0] px-5 py-3">
            <div>
              <h1 className="text-sm font-semibold text-[#18181B]">
                RealityCheck Shopping Assistant
              </h1>
              <p className="text-[11px] text-[#71717A]">
                Grounded multi-turn product &amp; policy verification
              </p>
            </div>
            <button
              type="button"
              onClick={startNewSession}
              className="rounded border border-[#E5E5E0] px-2.5 py-1 text-xs text-[#52525B] hover:bg-[#F3F1EC] hover:text-[#18181B]"
            >
              Reset Thread
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-5 space-y-5 min-h-[22rem]">
            {messages.length === 0 && (
              <div className="rounded-md border border-[#E5E5E0] bg-[#FAF9F6] p-5 space-y-4">
                <div className="space-y-1">
                  <p className="text-sm font-medium text-[#18181B]">
                    Start a constraint-retained shopping query
                  </p>
                  <p className="text-xs leading-relaxed text-[#52525B]">
                    Try stacking turns sequentially (e.g., category → budget → color), asking about
                    ambiguous items, testing out-of-catalogue queries, or checking store policies.
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {STARTER_PROMPTS.map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => void handleSend(p)}
                      className="rounded border border-[#E5E5E0] bg-white px-3 py-2 text-left text-xs text-[#18181B] hover:border-[#14452F] transition-colors"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((msg) => {
              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-[85%] rounded-md bg-[#18181B] px-4 py-2.5 text-sm text-white">
                      {msg.content}
                    </div>
                  </div>
                );
              }

              const resp = msg.response;
              const isSelected = resp && selectedResponse?.message_id === resp.message_id;
              return (
                <div
                  key={msg.id}
                  onClick={() => resp && setSelectedResponse(resp)}
                  className={`rounded-md border p-4 space-y-3 transition-colors ${
                    isSelected
                      ? "border-[#14452F]/45 bg-[#FAF9F6]"
                      : "border-[#E5E5E0] bg-[#FAF9F6]/60 hover:border-[#18181B]/25"
                  }`}
                >
                  {resp && (
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                      <span
                        className={`inline-flex items-center gap-1.5 font-mono uppercase tracking-wider font-medium ${
                          resp.response_type === "verified_answer"
                            ? "text-[#14452F]"
                            : resp.response_type === "clarification"
                            ? "text-amber-800"
                            : "text-[#991B1B]"
                        }`}
                      >
                        {resp.response_type === "verified_answer" && (
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        )}
                        {resp.response_type === "clarification" && (
                          <HelpCircle className="h-3.5 w-3.5" />
                        )}
                        {resp.response_type === "refusal" && (
                          <AlertCircle className="h-3.5 w-3.5" />
                        )}
                        {resp.response_type.replace("_", " ")}
                      </span>

                      <span className="font-mono text-[#71717A] tabular-nums">
                        {resp.telemetry.latency_ms.toFixed(1)} ms · {resp.telemetry.input_tokens}/
                        {resp.telemetry.output_tokens} tok
                      </span>
                    </div>
                  )}

                  <p className="whitespace-pre-line text-sm leading-relaxed text-[#18181B]">
                    {msg.content}
                  </p>

                  {/* Clarification disambiguation choices */}
                  {resp &&
                    resp.response_type === "clarification" &&
                    resp.products.length > 0 && (
                      <div className="space-y-1.5 pt-1">
                        <span className="text-[11px] font-medium text-[#52525B] block">
                          Select the exact product to inspect:
                        </span>
                        <div className="flex flex-col gap-1.5">
                          {resp.products.map((p) => (
                            <button
                              key={p.product_id}
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleSend(`Tell me the verified price and stock of ${p.product_id}`);
                              }}
                              className="flex items-center justify-between rounded border border-[#E5E5E0] bg-white px-3 py-2 text-left text-xs hover:border-[#14452F]"
                            >
                              <span className="font-medium text-[#18181B]">
                                {p.title} <span className="font-mono text-[#71717A]">({p.product_id})</span>
                              </span>
                              <span className="font-mono text-[#14452F]">Select</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                  {/* Verified compact inline SKU cards */}
                  {resp &&
                    resp.response_type === "verified_answer" &&
                    resp.products.length > 0 && (
                      <div className="grid grid-cols-1 gap-2 pt-1">
                        {resp.products.map((p) => (
                          <button
                            key={p.product_id}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedProductId(p.product_id);
                            }}
                            className="flex items-center justify-between rounded border border-[#E5E5E0] bg-white px-3 py-2 text-left text-xs hover:border-[#14452F]"
                          >
                            <div className="min-w-0 pr-3">
                              <div className="flex items-center gap-2 text-[10px] font-mono text-[#71717A]">
                                <span>{p.product_id}</span>
                                <span>·</span>
                                <span>{p.brand}</span>
                              </div>
                              <p className="font-medium text-[#18181B] truncate">{p.title}</p>
                            </div>
                            <div className="text-right shrink-0 tabular-nums">
                              <p className="font-semibold text-[#18181B]">
                                {formatInr(p.verified_price_inr)}
                              </p>
                              <p
                                className={`text-[10px] ${
                                  p.in_stock ? "text-[#14452F]" : "text-[#991B1B]"
                                }`}
                              >
                                {p.in_stock ? `In stock (${p.stock_qty})` : "Out of stock"}
                              </p>
                            </div>
                          </button>
                        ))}
                      </div>
                    )}

                  {resp && (
                    <div className="flex items-center justify-between border-t border-[#E5E5E0] pt-2 text-[11px] text-[#71717A]">
                      <span className="inline-flex items-center gap-1">
                        <Database className="h-3 w-3 text-[#14452F]" />
                        {resp.products.length} product(s) · {resp.policies.length} policy section(s)
                      </span>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedResponse(resp);
                          setMobilePanel("evidence");
                        }}
                        className="font-medium text-[#14452F] hover:underline"
                      >
                        Inspect evidence
                      </button>
                    </div>
                  )}
                </div>
              );
            })}

            {sending && (
              <div className="rounded-md border border-[#E5E5E0] bg-[#FAF9F6] p-4 text-xs text-[#52525B]">
                Retrieving SQLite/FAISS evidence and running deterministic verification...
              </div>
            )}

            {error && (
              <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-[#991B1B]">
                {error}
              </div>
            )}
            <div ref={scrollEndRef} />
          </div>

          {/* Composer */}
          <div className="border-t border-[#E5E5E0] bg-[#FAF9F6] p-4 space-y-2.5">
            {messages.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {["Under ₹2,000.", "Only black ones.", "What is the return policy?"].map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => void handleSend(q)}
                    className="rounded border border-[#E5E5E0] bg-white px-2 py-1 text-[11px] text-[#52525B] hover:text-[#18181B]"
                  >
                    {q}
                  </button>
                ))}
              </div>
            )}

            <form onSubmit={handleFormSubmit} className="flex gap-2">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask about products, budgets, comparisons, or store policies..."
                aria-label="Message RealityCheck assistant"
                className="flex-1 rounded-md border border-[#E5E5E0] bg-white px-3.5 py-2.5 text-sm text-[#18181B] placeholder:text-[#71717A] focus:border-[#14452F] focus:outline-none"
              />
              <button
                type="submit"
                disabled={sending || !input.trim()}
                className="inline-flex items-center gap-1.5 rounded-md bg-[#14452F] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#0F3524] disabled:opacity-45 transition-colors"
              >
                <Send className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">Send</span>
              </button>
            </form>
          </div>
        </section>

        {/* Right: Retrieved Products & Evidence Panel */}
        <aside className="hidden lg:block lg:col-span-4 bg-[#FAF9F6] lg:h-full lg:overflow-y-auto">
          <EvidencePanel response={selectedResponse} onSelectProduct={setSelectedProductId} />
        </aside>
      </div>

      <ProductDetailModal
        productId={selectedProductId}
        onClose={() => setSelectedProductId(null)}
      />
    </div>
  );
}
