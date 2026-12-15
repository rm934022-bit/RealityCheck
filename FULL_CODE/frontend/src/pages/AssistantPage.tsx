import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowDown,
  Check,
  Copy,
  FastForward,
  MessageSquarePlus,
  PanelLeft,
  PanelRight,
  RotateCcw,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
} from "lucide-react";
import { api, ApiError } from "@/api/client";
import type { AssistantTurnResult, FinalAction, VerificationDiagnostics } from "@/api/types";
import { ChatRecommendationStrip } from "@/components/ChatRecommendationStrip";
import { CitationPill } from "@/components/CitationPopover";
import { EvidenceInspector, type InspectedMessage } from "@/components/EvidenceInspector";
import { FactGateBadge } from "@/components/FactGateBadge";
import { ProgressiveMarkdown } from "@/components/ProgressiveMarkdown";
import {
  cardStaggerContainer,
  cardStaggerItem,
  messageEntrance,
  MOTION_DURATIONS,
  MOTION_EASE,
  panelSlideRight,
  sheetSlideUp,
} from "@/lib/motion";
import { type ResponseSpeed, useUIStore } from "@/store/useUIStore";

interface ChatTurnItem {
  turn: number;
  userQuery: string;
  response: AssistantTurnResult["response"];
  diagnostics?: AssistantTurnResult["diagnostics"];
  verification?: VerificationDiagnostics | null;
  pendingClarification?: AssistantTurnResult["state"]["pending_clarification"];
  animateInSession?: boolean;
}

const SUGGESTED_PROMPTS = [
  { label: "Discovery", query: "Show in stock Wireless Earbuds under ₹2,000" },
  { label: "Hinglish", query: "Sabse sasta yoga mat dikhao jo stock me ho" },
  { label: "Comparison", query: "Which is cheaper, SKU-JRA5EIMA or SKU-PUNR8JFD?" },
  { label: "Policy", query: "Cash on delivery kitne rupaye tak available hai?" },
];

const SPEED_OPTIONS: Array<{ value: ResponseSpeed; label: string }> = [
  { value: "normal", label: "Normal" },
  { value: "fast", label: "Fast" },
  { value: "instant", label: "Instant" },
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
    responseSpeed,
    setResponseSpeed,
    showToast,
  } = useUIStore();

  const [messages, setMessages] = useState<ChatTurnItem[]>([]);
  const [selectedTurn, setSelectedTurn] = useState<InspectedMessage | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<{ kind: "product" | "policy"; id: string } | null>(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [pendingUserQuery, setPendingUserQuery] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lastFailedQuery, setLastFailedQuery] = useState<string | null>(null);
  const [liveStreamingQid, setLiveStreamingQid] = useState<string | null>(null);
  const [revealPaused, setRevealPaused] = useState(false);
  const [completedQids, setCompletedQids] = useState<Record<string, boolean>>({});
  const [copiedQid, setCopiedQid] = useState<string | null>(null);
  const [showScrollDown, setShowScrollDown] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const scrollViewportRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const isNearBottomRef = useRef<boolean>(true);
  const scrollPosByCidRef = useRef<Record<string, number>>({});
  const prevCidRef = useRef<string | null>(null);
  const consumedUrlQueryRef = useRef<string | null>(null);
  const skipHistoryFetchForCidRef = useRef<string | null>(null);

  const activeSession = sessions.find((s) => s.conversationId === activeConversationId) ?? null;

  // Save/restore scroll positions smoothly when switching conversations
  useEffect(() => {
    const vp = scrollViewportRef.current;
    if (vp && prevCidRef.current) {
      scrollPosByCidRef.current[prevCidRef.current] = vp.scrollTop;
    }
    prevCidRef.current = activeConversationId;
  }, [activeConversationId]);

  // Auto-resize composer textarea cleanly
  useEffect(() => {
    const el = composerRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(160, Math.max(44, el.scrollHeight))}px`;
  }, [input]);

  // Load persisted messages when switching to an existing saved session or reloading (NO replay streaming!)
  useEffect(() => {
    if (!activeSession) {
      setMessages([]);
      setSelectedTurn(null);
      setLiveStreamingQid(null);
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
        setLiveStreamingQid(null);
        setRevealPaused(false);
        const doneMap: Record<string, boolean> = {};
        setMessages((prev) => {
          const prevByQid = new Map(prev.map((p) => [p.response.question_id, p]));
          const mapped: ChatTurnItem[] = res.messages.map((m) => {
            doneMap[m.question_id] = true;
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
              animateInSession: false,
            };
          });
          setCompletedQids((cur) => ({ ...cur, ...doneMap }));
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

        // Restore saved scroll position if returning to an earlier conversation
        requestAnimationFrame(() => {
          const vp = scrollViewportRef.current;
          if (!vp) return;
          const saved = scrollPosByCidRef.current[activeSession.conversationId];
          if (typeof saved === "number") {
            vp.scrollTop = saved;
          }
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

  const scrollToBottom = useCallback((smooth = true) => {
    const vp = scrollViewportRef.current;
    if (!vp) return;
    isNearBottomRef.current = true;
    setShowScrollDown(false);
    vp.scrollTo({ top: vp.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  }, []);

  const handleViewportScroll = useCallback(() => {
    const vp = scrollViewportRef.current;
    if (!vp) return;
    const distFromBottom = vp.scrollHeight - vp.scrollTop - vp.clientHeight;
    const near = distFromBottom < 85;
    isNearBottomRef.current = near;
    setShowScrollDown(!near && vp.scrollHeight > vp.clientHeight + 40);
    if (activeConversationId) {
      scrollPosByCidRef.current[activeConversationId] = vp.scrollTop;
    }
  }, [activeConversationId]);

  const handleRevealProgress = useCallback(() => {
    if (!isNearBottomRef.current) return;
    const vp = scrollViewportRef.current;
    if (vp) {
      vp.scrollTop = vp.scrollHeight;
    }
  }, []);

  const sendQuery = async (rawText: string, forceNewConversation = false) => {
    const query = rawText.trim();
    if (!query || loading) return;

    // If a previous turn was still revealing progressively, complete it cleanly first
    if (liveStreamingQid) {
      setCompletedQids((c) => ({ ...c, [liveStreamingQid]: true }));
      setLiveStreamingQid(null);
      setRevealPaused(false);
    }

    setInput("");
    setErrorMsg(null);
    setLastFailedQuery(null);
    setPendingUserQuery(query);
    setLoading(true);
    isNearBottomRef.current = true;
    requestAnimationFrame(() => scrollToBottom(true));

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

      const qid = res.response.question_id;
      const item: ChatTurnItem = {
        turn: res.turn,
        userQuery: query,
        response: res.response,
        diagnostics: res.diagnostics,
        verification: res.diagnostics.verification,
        pendingClarification: res.state.pending_clarification,
        animateInSession: true,
      };
      setPendingUserQuery(null);
      setLiveStreamingQid(responseSpeed === "instant" ? null : qid);
      setRevealPaused(false);
      if (responseSpeed === "instant") {
        setCompletedQids((c) => ({ ...c, [qid]: true }));
      }
      setMessages((prev) => (forceNewConversation ? [item] : [...prev, item]));
      setSelectedTurn({
        response: res.response,
        diagnostics: res.diagnostics,
        verification: res.diagnostics.verification,
      });
      setSelectedCitation(null);
      requestAnimationFrame(() => scrollToBottom(true));
    } catch (err) {
      setPendingUserQuery(null);
      if (err instanceof DOMException && err.name === "AbortError") {
        setErrorMsg("Backend request was cancelled before a response completed.");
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
    setLiveStreamingQid(null);
    setPendingUserQuery(null);
    setMobileSidebarOpen(false);
  };

  const handleDeleteSession = async (cid: string, tok: string) => {
    try {
      await api.deleteConversation(cid, tok);
    } catch {
      // Ignore if already deleted on backend
    }
    removeSession(cid);
  };

  const handleSkipReveal = (qid: string) => {
    setCompletedQids((c) => ({ ...c, [qid]: true }));
    if (liveStreamingQid === qid) {
      setLiveStreamingQid(null);
      setRevealPaused(false);
    }
    showToast("Full verified response shown", "info");
  };

  const handleStopAction = () => {
    if (loading) {
      abortRef.current?.abort();
      return;
    }
    if (liveStreamingQid && !completedQids[liveStreamingQid]) {
      setRevealPaused(true);
    }
  };

  const handleCopy = async (qid: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedQid(qid);
      showToast("Response copied to clipboard", "success");
      window.setTimeout(() => setCopiedQid((cur) => (cur === qid ? null : cur)), 1800);
    } catch {
      showToast("Clipboard unavailable in this browser context", "warning");
    }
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

  const isRevealingLive = Boolean(liveStreamingQid && !completedQids[liveStreamingQid] && !revealPaused);
  const stopActive = loading || isRevealingLive;

  const sidebarList = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-[var(--border)] p-3">
        <button
          type="button"
          onClick={handleNewConversation}
          className="rc-pressable inline-flex flex-1 items-center justify-center gap-2 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-2 text-xs font-medium hover:border-[var(--accent)]"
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
                className={`group flex items-center justify-between rounded-lg px-2.5 py-2 text-xs transition-colors ${
                  isActive
                    ? "bg-[var(--bg-card)] border border-[var(--border-strong)] font-medium shadow-2xs"
                    : "hover:bg-[var(--bg-card)]/70 text-[var(--text-secondary)]"
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    setActiveConversationId(s.conversationId);
                    setMobileSidebarOpen(false);
                  }}
                  className="min-w-0 flex-1 truncate text-left"
                >
                  {s.title}
                </button>
                <button
                  type="button"
                  onClick={() => handleDeleteSession(s.conversationId, s.sessionToken)}
                  className="ml-1 rounded p-1 text-[var(--text-muted)] hover:text-[var(--danger)] transition-colors"
                  aria-label={`Delete conversation ${s.title}`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            );
          })
        )}
      </div>
    </div>
  );

  return (
    <div className="mx-auto flex h-[calc(100vh-4rem)] max-w-7xl overflow-hidden border-x border-[var(--border)]">
      {/* Desktop Conversation Sidebar */}
      <AnimatePresence initial={false}>
        {sidebarOpen && (
          <motion.aside
            initial={{ width: 0, opacity: 0 }}
            animate={{ width: 256, opacity: 1 }}
            exit={{ width: 0, opacity: 0 }}
            transition={{ duration: MOTION_DURATIONS.panel, ease: MOTION_EASE }}
            className="hidden md:flex shrink-0 overflow-hidden border-r border-[var(--border)] bg-[var(--bg-secondary)] flex-col"
            aria-label="Conversation history"
          >
            <div className="w-64 h-full">{sidebarList}</div>
          </motion.aside>
        )}
      </AnimatePresence>

      {/* Mobile Conversation Drawer */}
      <AnimatePresence>
        {mobileSidebarOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: MOTION_DURATIONS.micro }}
            className="fixed inset-0 z-50 flex bg-black/40 md:hidden"
            onClick={() => setMobileSidebarOpen(false)}
          >
            <motion.aside
              initial={{ x: -260 }}
              animate={{ x: 0 }}
              exit={{ x: -260 }}
              transition={{ duration: MOTION_DURATIONS.panel, ease: MOTION_EASE }}
              onClick={(e) => e.stopPropagation()}
              className="h-full w-64 bg-[var(--bg-secondary)] shadow-xl"
              aria-label="Mobile conversation history"
            >
              {sidebarList}
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Centre Chat Area */}
      <section className="relative flex min-w-0 flex-1 flex-col bg-[var(--bg-main)]" aria-label="Shopping assistant chat">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                if (window.innerWidth < 768) {
                  setMobileSidebarOpen((v) => !v);
                } else {
                  setSidebarOpen(!sidebarOpen);
                }
              }}
              className="rc-pressable rounded-md border border-[var(--border)] p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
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

          <div className="flex items-center gap-2">
            <div
              className="hidden sm:inline-flex items-center rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] p-0.5 text-[11px]"
              role="group"
              aria-label="Response presentation speed"
            >
              {SPEED_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setResponseSpeed(opt.value)}
                  className={`rounded px-2 py-0.5 font-medium transition-colors ${
                    responseSpeed === opt.value
                      ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-2xs"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setInspectorOpen(!inspectorOpen)}
              className="rc-pressable inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] px-2.5 py-1 text-[var(--text-secondary)] hover:bg-[var(--bg-secondary)]"
              aria-label="Toggle evidence inspector"
            >
              <PanelRight className="h-4 w-4" />
              <span className="hidden sm:inline">Evidence</span>
            </button>
          </div>
        </div>

        {/* Messages Viewport */}
        <div
          ref={scrollViewportRef}
          onScroll={handleViewportScroll}
          className="flex-1 overflow-y-auto px-4 py-6 sm:px-6"
          aria-live="polite"
        >
          {messages.length === 0 && !loading ? (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: MOTION_DURATIONS.card, ease: MOTION_EASE }}
              className="mx-auto max-w-2xl py-10 space-y-6"
            >
              <div className="space-y-2.5">
                <span className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] px-2.5 py-1 text-xs font-medium text-[var(--accent)]">
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  RealityCheck Grounded Assistant
                </span>
                <h1 className="font-display text-2xl font-bold sm:text-3xl">What are you looking for?</h1>
                <p className="text-sm text-[var(--text-secondary)]">
                  Ask in English or Hinglish. Every product price, attribute, and store policy claim is verified by
                  FactGate before display.
                </p>
              </div>
              <motion.div
                variants={cardStaggerContainer}
                initial="hidden"
                animate="visible"
                className="grid gap-2.5 sm:grid-cols-2"
              >
                {SUGGESTED_PROMPTS.map((sp) => (
                  <motion.button
                    key={sp.query}
                    variants={cardStaggerItem}
                    type="button"
                    onClick={() => void sendQuery(sp.query)}
                    className="rc-pressable rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-3.5 text-left hover:-translate-y-0.5 hover:border-[var(--accent)] transition-all"
                  >
                    <span className="font-mono-code text-[10px] uppercase tracking-wider text-[var(--accent)]">
                      {sp.label}
                    </span>
                    <p className="mt-1 text-sm font-medium text-[var(--text-primary)]">{sp.query}</p>
                  </motion.button>
                ))}
              </motion.div>
            </motion.div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-6">
              {messages.map((m) => {
                const qid = m.response.question_id;
                const isLiveStreaming = liveStreamingQid === qid && !completedQids[qid];
                const isRevealed = Boolean(completedQids[qid]) || !m.animateInSession;
                const ver = m.diagnostics?.verification ?? m.verification ?? null;

                return (
                  <div key={`${m.turn}-${qid}`} className="space-y-3">
                    {/* User Bubble */}
                    <motion.div
                      variants={messageEntrance}
                      initial={m.animateInSession ? "hidden" : false}
                      animate="visible"
                      className="flex justify-end"
                    >
                      <div className="max-w-[85%] rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-4 py-2.5 text-sm">
                        {m.userQuery}
                      </div>
                    </motion.div>

                    {/* Assistant Grounded Response */}
                    <motion.div
                      variants={messageEntrance}
                      initial={m.animateInSession ? "hidden" : false}
                      animate="visible"
                      onClick={() => {
                        setSelectedTurn({
                          response: m.response,
                          diagnostics: m.diagnostics,
                          verification: m.verification,
                        });
                        setSelectedCitation(null);
                      }}
                      className={`cursor-pointer rounded-2xl border bg-[var(--bg-card)] p-4 transition-colors ${
                        selectedTurn?.response.question_id === qid
                          ? "border-[var(--accent)]"
                          : "border-[var(--border)] hover:border-[var(--border-strong)]"
                      }`}
                    >
                      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="flex h-6 w-6 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--accent)]">
                            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                          </span>
                          <span className="font-mono-code text-[11px] uppercase text-[var(--text-secondary)]">
                            {actionLabel(m.response.action)}
                          </span>
                          <FactGateBadge verification={ver} status={ver?.release_status ?? "UNAVAILABLE"} compact />
                        </div>
                        <span
                          className="font-mono-code text-[11px] tabular-nums text-[var(--text-muted)]"
                          title="Measured backend processing + FactGate time (excludes client reveal animation)"
                        >
                          Backend: {m.response.latency_ms} ms
                        </span>
                      </div>

                      <ProgressiveMarkdown
                        text={m.response.answer_text}
                        animate={Boolean(m.animateInSession)}
                        speed={responseSpeed}
                        revealedComplete={isRevealed}
                        paused={isLiveStreaming && revealPaused}
                        onRevealProgress={handleRevealProgress}
                        onRevealComplete={() => {
                          setCompletedQids((c) => ({ ...c, [qid]: true }));
                          setLiveStreamingQid((cur) => (cur === qid ? null : cur));
                          setRevealPaused(false);
                        }}
                      />

                      {/* Live reveal status & Skip / Resume controls */}
                      {isLiveStreaming && (
                        <div className="mt-2.5 flex flex-wrap items-center gap-2 text-[11px] text-[var(--text-secondary)]">
                          {revealPaused && <span className="text-[var(--warning)]">Presentation paused</span>}
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleSkipReveal(qid);
                            }}
                            className="rc-pressable inline-flex items-center gap-1 rounded border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-2 py-0.5 font-medium text-[var(--text-primary)] hover:border-[var(--accent)]"
                          >
                            <FastForward className="h-3 w-3" aria-hidden="true" />
                            Show complete response
                          </button>
                        </div>
                      )}

                      {/* Clarification interactive option buttons */}
                      {isRevealed &&
                        m.response.action === "clarify" &&
                        m.pendingClarification?.options &&
                        m.pendingClarification.options.length > 0 && (
                          <div className="mt-3 flex flex-wrap gap-2">
                            {m.pendingClarification.options.map((opt) => (
                              <button
                                key={opt.product_id}
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  void sendQuery(opt.product_id);
                                }}
                                className="rc-pressable rounded-lg border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-3 py-1.5 text-xs font-medium hover:border-[var(--accent)]"
                              >
                                {opt.product_id} · ₹{opt.price_inr}
                              </button>
                            ))}
                          </div>
                        )}

                      {/* Staggered recommendation product cards when verified answer cites products */}
                      {isRevealed && m.response.action === "answer" && m.response.cited_product_ids.length > 0 && (
                        <ChatRecommendationStrip
                          productIds={m.response.cited_product_ids}
                          animate={Boolean(m.animateInSession)}
                          onInspectProduct={(pid) => {
                            setSelectedTurn({
                              response: m.response,
                              diagnostics: m.diagnostics,
                              verification: m.verification,
                            });
                            setSelectedCitation({ kind: "product", id: pid });
                            setInspectorOpen(true);
                          }}
                        />
                      )}

                      {/* Citations + Copy / Rerun action row */}
                      {isRevealed && (
                        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5">
                          <div className="flex flex-wrap gap-1.5">
                            {m.response.cited_product_ids.map((pid) => (
                              <CitationPill
                                key={pid}
                                kind="product"
                                id={pid}
                                active={selectedTurn?.response.question_id === qid && selectedCitation?.kind === "product" && selectedCitation.id === pid}
                                onInspect={() => {
                                  setSelectedTurn({
                                    response: m.response,
                                    diagnostics: m.diagnostics,
                                    verification: m.verification,
                                  });
                                  setSelectedCitation({ kind: "product", id: pid });
                                  setInspectorOpen(true);
                                }}
                              />
                            ))}
                            {m.response.cited_policy_sections.map((sec) => (
                              <CitationPill
                                key={sec}
                                kind="policy"
                                id={sec}
                                active={selectedTurn?.response.question_id === qid && selectedCitation?.kind === "policy" && selectedCitation.id === sec}
                                onInspect={() => {
                                  setSelectedTurn({
                                    response: m.response,
                                    diagnostics: m.diagnostics,
                                    verification: m.verification,
                                  });
                                  setSelectedCitation({ kind: "policy", id: sec });
                                  setInspectorOpen(true);
                                }}
                              />
                            ))}
                          </div>

                          <div className="flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)]">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleCopy(qid, m.response.answer_text);
                              }}
                              className="rc-pressable inline-flex items-center gap-1 rounded px-2 py-0.5 hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
                              aria-label="Copy assistant response"
                            >
                              {copiedQid === qid ? <Check className="h-3 w-3 text-[var(--verified)]" /> : <Copy className="h-3 w-3" />}
                              {copiedQid === qid ? "Copied" : "Copy"}
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void sendQuery(m.userQuery, true);
                              }}
                              className="rc-pressable inline-flex items-center gap-1 rounded px-2 py-0.5 hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
                              title="Rerun this query in a clean verification thread without altering existing turns"
                            >
                              <RotateCcw className="h-3 w-3" />
                              Rerun
                            </button>
                          </div>
                        </div>
                      )}
                    </motion.div>
                  </div>
                );
              })}

              {/* Immediate User Acknowledgement + Neutral Animated Backend Processing Indicator */}
              {loading && pendingUserQuery && (
                <div className="space-y-3">
                  <motion.div
                    variants={messageEntrance}
                    initial="hidden"
                    animate="visible"
                    className="flex justify-end"
                  >
                    <div className="max-w-[85%] rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-secondary)] px-4 py-2.5 text-sm">
                      {pendingUserQuery}
                    </div>
                  </motion.div>
                  <motion.div
                    variants={messageEntrance}
                    initial="hidden"
                    animate="visible"
                    className="flex items-center gap-3 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] px-4 py-3 text-xs text-[var(--text-secondary)]"
                  >
                    <span className="flex h-6 w-6 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--bg-secondary)] text-[var(--accent)]">
                      <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                    </span>
                    <div className="flex items-center gap-1.5" aria-hidden="true">
                      <span className="rc-dot-1 h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
                      <span className="rc-dot-2 h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
                      <span className="rc-dot-3 h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
                    </div>
                    <span>Retrieving evidence and verifying with FactGate…</span>
                  </motion.div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Floating Scroll-to-Bottom Button */}
        <AnimatePresence>
          {showScrollDown && (
            <motion.button
              type="button"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 8 }}
              transition={{ duration: MOTION_DURATIONS.micro, ease: MOTION_EASE }}
              onClick={() => scrollToBottom(true)}
              className="rc-pressable absolute bottom-24 right-6 z-20 inline-flex items-center gap-1.5 rounded-full border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] shadow-md hover:border-[var(--accent)]"
              aria-label="Scroll to bottom"
            >
              <ArrowDown className="h-3.5 w-3.5" />
              Latest
            </motion.button>
          )}
        </AnimatePresence>

        {/* Auto-Expanding Chat Composer */}
        <div className="border-t border-[var(--border)] bg-[var(--bg-card)] p-3 sm:p-4">
          {errorMsg && (
            <div className="mx-auto mb-2 flex max-w-3xl items-center justify-between rounded-lg border border-[var(--danger)]/30 bg-[var(--danger-bg)] px-3 py-2 text-xs text-[var(--danger)]">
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
            className="mx-auto flex max-w-3xl items-end gap-2 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-main)] p-1.5 transition-colors focus-within:border-[var(--accent)]"
          >
            <label htmlFor="chat-composer" className="sr-only">
              Message RealityCheck
            </label>
            <textarea
              ref={composerRef}
              id="chat-composer"
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              maxLength={1000}
              placeholder="Ask about products, prices, attributes, comparisons, or store policies… (Enter to send, Shift+Enter for newline)"
              className="min-h-[44px] max-h-40 flex-1 resize-none bg-transparent px-2.5 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
            />
            {stopActive ? (
              <button
                type="button"
                onClick={handleStopAction}
                className="rc-pressable inline-flex h-10 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--danger)]/40 bg-[var(--danger-bg)] px-3.5 text-xs font-medium text-[var(--danger)]"
                aria-label={loading ? "Cancel request" : "Stop response presentation"}
              >
                <Square className="h-3.5 w-3.5" />
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                className="rc-pressable inline-flex h-10 shrink-0 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-4 text-xs font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-40"
              >
                <Send className="h-3.5 w-3.5" aria-hidden="true" />
                Send
              </button>
            )}
          </form>
        </div>
      </section>

      {/* Desktop Evidence Inspector Panel */}
      <AnimatePresence initial={false}>
        {inspectorOpen && (
          <motion.aside
            variants={panelSlideRight}
            initial="hidden"
            animate="visible"
            exit="exit"
            className="hidden md:block w-80 shrink-0 border-l border-[var(--border)] bg-[var(--bg-secondary)]"
            aria-label="Evidence inspector"
          >
            <EvidenceInspector
              selected={selectedTurn}
              initialCitation={selectedCitation}
              onClose={() => setInspectorOpen(false)}
            />
          </motion.aside>
        )}
      </AnimatePresence>

      {/* Mobile Bottom Sheet Evidence Inspector */}
      <AnimatePresence>
        {inspectorOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: MOTION_DURATIONS.micro }}
            className="fixed inset-0 z-50 flex items-end bg-black/40 md:hidden"
            role="dialog"
            aria-label="Evidence inspector drawer"
            onClick={() => setInspectorOpen(false)}
          >
            <motion.div
              variants={sheetSlideUp}
              initial="hidden"
              animate="visible"
              exit="exit"
              onClick={(e) => e.stopPropagation()}
              className="h-[78vh] w-full rounded-t-2xl bg-[var(--bg-secondary)] shadow-xl"
            >
              <EvidenceInspector
                selected={selectedTurn}
                initialCitation={selectedCitation}
                onClose={() => setInspectorOpen(false)}
              />
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
