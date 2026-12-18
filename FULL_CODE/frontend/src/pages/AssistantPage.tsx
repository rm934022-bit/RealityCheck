import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  Copy,
  Eye,
  FastForward,
  MessageSquarePlus,
  PanelLeft,
  Pencil,
  RotateCcw,
  Search,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { api, ApiError } from "@/api/client";
import type { AssistantTurnResult, FeedbackSessionItem, VerificationDiagnostics } from "@/api/types";
import { BrandLogo } from "@/components/BrandLogo";
import { ChatRecommendationStrip } from "@/components/ChatRecommendationStrip";
import { CitationPill } from "@/components/CitationPopover";
import { EvidenceInspector, type InspectedMessage } from "@/components/EvidenceInspector";
import { FactGateBadge } from "@/components/FactGateBadge";
import { MessageFeedbackBar } from "@/components/MessageFeedbackBar";
import { ProgressiveMarkdown } from "@/components/ProgressiveMarkdown";
import { validateResponseEvidenceSync } from "@/lib/evidenceSync";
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
  conversationId: string;
  turn: number;
  messageId: string;
  questionId: string;
  responseId: string;
  userQuery: string;
  response: AssistantTurnResult["response"];
  recommendedProductIds: string[];
  supportingProductIds: string[];
  reasonCode?: string | null;
  absentProductTerm?: string | null;
  diagnostics?: AssistantTurnResult["diagnostics"];
  verification?: VerificationDiagnostics | null;
  pendingClarification?: AssistantTurnResult["state"]["pending_clarification"];
  animateInSession?: boolean;
}

interface InspectedTurnKey {
  conversationId: string;
  messageId: string;
  responseId: string;
}

const SUGGESTED_PROMPTS = [
  { label: "Discovery", query: "Show in stock Wireless Earbuds under ₹2,000" },
  { label: "Hinglish", query: "Sabse sasta yoga mat dikhao jo stock me ho" },
  { label: "Comparison", query: "Which is cheaper, SKU-JRA5EIMA or SKU-PUNR8JFD?" },
  { label: "Policy", query: "Is shipping free for an order worth ₹499?" },
];

const SPEED_OPTIONS: Array<{ value: ResponseSpeed; label: string }> = [
  { value: "normal", label: "Normal" },
  { value: "fast", label: "Fast" },
  { value: "instant", label: "Instant" },
];

const BULLET_WITH_SKU_RE = /^\s*[-*•]\s+.*SKU-[A-Z0-9]+/;

/** Separates concise intro/non-bullet factual prose from canonical card-rendered SKU bullets so products are never listed twice. */
function splitCanonicalRecommendationProse(
  answerText: string,
  hasCanonicalCards: boolean,
): { displayText: string; hasCollapsedBulletList: boolean } {
  if (!hasCanonicalCards) {
    return { displayText: answerText, hasCollapsedBulletList: false };
  }
  const lines = answerText.split("\n");
  const nonBulletLines: string[] = [];
  let bulletCount = 0;
  for (const line of lines) {
    if (BULLET_WITH_SKU_RE.test(line)) {
      bulletCount += 1;
    } else {
      nonBulletLines.push(line);
    }
  }
  if (bulletCount === 0) {
    return { displayText: answerText, hasCollapsedBulletList: false };
  }
  const cleanedIntro = nonBulletLines.join("\n").trim();
  return {
    displayText: cleanedIntro || "Matching verified products from the official catalogue:",
    hasCollapsedBulletList: true,
  };
}

export default function AssistantPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const {
    sessions,
    activeConversationId,
    upsertSession,
    renameSession,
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
  const [inspectedKey, setInspectedKey] = useState<InspectedTurnKey | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<{ kind: "product" | "policy"; id: string } | null>(null);
  const [input, setInput] = useState("");
  const [sidebarSearch, setSidebarSearch] = useState("");
  const [editingCid, setEditingCid] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [expandedRawTextQids, setExpandedRawTextQids] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(false);
  const [pendingUserQuery, setPendingUserQuery] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [lastFailedQuery, setLastFailedQuery] = useState<string | null>(null);
  const [liveStreamingQid, setLiveStreamingQid] = useState<string | null>(null);
  const [revealPaused, setRevealPaused] = useState(false);
  const [completedQids, setCompletedQids] = useState<Record<string, boolean>>({});
  const [copiedQid, setCopiedQid] = useState<string | null>(null);
  const [feedbackByMessageId, setFeedbackByMessageId] = useState<Record<string, FeedbackSessionItem>>({});
  const [showScrollDown, setShowScrollDown] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const requestEpochRef = useRef<number>(0);
  const activeCidRef = useRef<string | null>(activeConversationId);
  const scrollViewportRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const isNearBottomRef = useRef<boolean>(true);
  const scrollPosByCidRef = useRef<Record<string, number>>({});
  const prevCidRef = useRef<string | null>(null);
  const consumedUrlQueryRef = useRef<string | null>(null);
  const skipHistoryFetchForCidRef = useRef<string | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
    };
  }, []);

  activeCidRef.current = activeConversationId;

  const activeSession = sessions.find((s) => s.conversationId === activeConversationId) ?? null;

  const filteredSessions = useMemo(() => {
    const q = sidebarSearch.trim().toLowerCase();
    if (!q) return sessions;
    return sessions.filter((s) => s.title.toLowerCase().includes(q) || s.conversationId.toLowerCase().includes(q));
  }, [sessions, sidebarSearch]);

  // Derive inspected message strictly from immutable (conversationId, messageId, responseId) within current messages
  const selectedInspected: InspectedMessage | null = useMemo(() => {
    if (!inspectedKey || inspectedKey.conversationId !== activeConversationId) return null;
    const match = messages.find(
      (m) =>
        m.conversationId === inspectedKey.conversationId &&
        m.messageId === inspectedKey.messageId &&
        m.responseId === inspectedKey.responseId,
    );
    if (!match) return null;
    return {
      conversationId: match.conversationId,
      activeConversationId,
      turn: match.turn,
      messageId: match.messageId,
      questionId: match.questionId,
      responseId: match.responseId,
      userQuery: match.userQuery,
      response: match.response,
      recommendedProductIds: match.recommendedProductIds,
      supportingProductIds: match.supportingProductIds,
      diagnostics: match.diagnostics,
      verification: match.verification,
    };
  }, [inspectedKey, activeConversationId, messages]);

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
      setInspectedKey(null);
      setSelectedCitation(null);
      setLiveStreamingQid(null);
      return;
    }
    if (skipHistoryFetchForCidRef.current === activeSession.conversationId) {
      skipHistoryFetchForCidRef.current = null;
      return;
    }

    const targetCid = activeSession.conversationId;
    const fetchEpoch = requestEpochRef.current;
    const ctrl = new AbortController();

    api
      .getConversationMessages(targetCid, activeSession.sessionToken, ctrl.signal)
      .then((res) => {
        if (requestEpochRef.current !== fetchEpoch || activeCidRef.current !== targetCid) {
          return;
        }
        setLiveStreamingQid(null);
        setRevealPaused(false);
        const doneMap: Record<string, boolean> = {};
        setMessages((prev) => {
          const prevByQid = new Map(prev.filter((p) => p.conversationId === targetCid).map((p) => [p.questionId, p]));
          const mapped: ChatTurnItem[] = res.messages.map((m) => {
            doneMap[m.question_id] = true;
            const existing = prevByQid.get(m.question_id);
            const mid = m.message_id || existing?.messageId || `M-${m.question_id}`;
            const rid = m.response_id || existing?.responseId || m.verification?.response_id || `R-${m.question_id}`;
            const recIds =
              m.recommended_product_ids && m.recommended_product_ids.length > 0
                ? m.recommended_product_ids
                : (existing?.recommendedProductIds ?? []);
            const suppIds =
              m.supporting_product_ids && m.supporting_product_ids.length > 0
                ? m.supporting_product_ids
                : (existing?.supportingProductIds ?? []);

            return {
              conversationId: targetCid,
              turn: m.turn,
              messageId: mid,
              questionId: m.question_id,
              responseId: rid,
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
              recommendedProductIds: recIds,
              supportingProductIds: suppIds,
              reasonCode: m.reason_code ?? existing?.reasonCode ?? null,
              absentProductTerm: existing?.absentProductTerm ?? null,
              diagnostics: existing?.diagnostics,
              verification: existing?.diagnostics?.verification ?? existing?.verification ?? m.verification ?? null,
              pendingClarification: existing?.pendingClarification,
              animateInSession: false,
            };
          });
          setCompletedQids((cur) => ({ ...cur, ...doneMap }));
          return mapped;
        });

        // Clear any stale selection belonging to a different conversation
        setInspectedKey((cur) => (cur?.conversationId === targetCid ? cur : null));
        setSelectedCitation(null);

        requestAnimationFrame(() => {
          const vp = scrollViewportRef.current;
          if (!vp) return;
          const saved = scrollPosByCidRef.current[targetCid];
          if (typeof saved === "number") {
            vp.scrollTop = saved;
          }
        });
        void api
          .listSessionFeedback(targetCid, activeSession.sessionToken, ctrl.signal)
          .then((fbRes) => {
            if (requestEpochRef.current !== fetchEpoch || activeCidRef.current !== targetCid) return;
            if (!Array.isArray(fbRes?.items)) return;
            setFeedbackByMessageId((prev) => {
              const next = { ...prev };
              for (const fi of fbRes.items) {
                next[fi.message_id] = fi;
              }
              return next;
            });
          })
          .catch(() => {
            // Best-effort lookup; never blocks conversation loading
          });
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (requestEpochRef.current !== fetchEpoch || activeCidRef.current !== targetCid) return;
        if (err instanceof ApiError && err.status === 404) {
          removeSession(targetCid);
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

    if (liveStreamingQid) {
      setCompletedQids((c) => ({ ...c, [liveStreamingQid]: true }));
      setLiveStreamingQid(null);
      setRevealPaused(false);
    }

    requestEpochRef.current += 1;
    const launchEpoch = requestEpochRef.current;

    if (forceNewConversation) {
      setMessages([]);
      setInspectedKey(null);
      setSelectedCitation(null);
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
        if (requestEpochRef.current !== launchEpoch) return;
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

      // Guard against stale async completion if user switched conversations or started a new thread mid-flight
      if (requestEpochRef.current !== launchEpoch) {
        return;
      }

      skipHistoryFetchForCidRef.current = res.conversation_id;
      activeCidRef.current = res.conversation_id;
      upsertSession({
        conversationId: res.conversation_id,
        sessionToken: tok,
        title: messages.length === 0 || forceNewConversation ? query.slice(0, 44) : activeSession?.title || query.slice(0, 44),
        updatedAt: new Date().toISOString(),
      });

      const qid = res.response.question_id;
      const mid = res.message_id || `M-${qid}`;
      const rid = res.response_id || res.diagnostics.verification.response_id || `R-${qid}`;
      const recIds = res.recommended_product_ids ?? [];
      const suppIds = res.supporting_product_ids ?? [];

      const item: ChatTurnItem = {
        conversationId: res.conversation_id,
        turn: res.turn,
        messageId: mid,
        questionId: qid,
        responseId: rid,
        userQuery: query,
        response: res.response,
        recommendedProductIds: recIds,
        supportingProductIds: suppIds,
        reasonCode: res.diagnostics.reason_code,
        absentProductTerm: res.absent_product_term ?? null,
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
      setMessages((prev) => (forceNewConversation ? [item] : [...prev.filter((x) => x.conversationId === res.conversation_id), item]));
      // Keep inspected message bound to this exact turn (do NOT force inspector open; preserve user closed preference)
      setInspectedKey({
        conversationId: res.conversation_id,
        messageId: mid,
        responseId: rid,
      });
      setSelectedCitation(null);
      requestAnimationFrame(() => scrollToBottom(true));
    } catch (err) {
      if (requestEpochRef.current !== launchEpoch) return;
      setPendingUserQuery(null);
      if (err instanceof DOMException && err.name === "AbortError") {
        setErrorMsg("Backend request was cancelled before a response completed.");
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Unable to reach assistant backend.");
        setLastFailedQuery(query);
      }
    } finally {
      if (requestEpochRef.current === launchEpoch) {
        setLoading(false);
        abortRef.current = null;
      }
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

  const handleSelectSession = (cid: string) => {
    if (cid === activeConversationId) {
      setMobileSidebarOpen(false);
      return;
    }
    abortRef.current?.abort();
    requestEpochRef.current += 1;
    activeCidRef.current = cid;
    setLoading(false);
    setPendingUserQuery(null);
    setErrorMsg(null);
    setLiveStreamingQid(null);
    setInspectedKey(null);
    setSelectedCitation(null);
    setMessages([]);
    setActiveConversationId(cid);
    setMobileSidebarOpen(false);
  };

  const handleNewConversation = () => {
    abortRef.current?.abort();
    requestEpochRef.current += 1;
    activeCidRef.current = null;
    setLoading(false);
    setActiveConversationId(null);
    setMessages([]);
    setInspectedKey(null);
    setSelectedCitation(null);
    setErrorMsg(null);
    setLiveStreamingQid(null);
    setPendingUserQuery(null);
    setMobileSidebarOpen(false);
  };

  const handleDeleteSession = async (cid: string, tok: string) => {
    if (cid === activeConversationId) {
      abortRef.current?.abort();
      requestEpochRef.current += 1;
      setInspectedKey(null);
      setSelectedCitation(null);
    }
    try {
      await api.deleteConversation(cid, tok);
    } catch {
      // Ignore if already deleted on backend
    }
    removeSession(cid);
  };

  const handleOpenEvidence = (
    m: ChatTurnItem,
    citation: { kind: "product" | "policy"; id: string } | null = null,
  ) => {
    setInspectedKey({
      conversationId: m.conversationId,
      messageId: m.messageId,
      responseId: m.responseId,
    });
    setSelectedCitation(citation);
    setInspectorOpen(true);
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
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = window.setTimeout(() => setCopiedQid((cur) => (cur === qid ? null : cur)), 1800);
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

  const isRevealingLive = Boolean(liveStreamingQid && !completedQids[liveStreamingQid] && !revealPaused);
  const stopActive = loading || isRevealingLive;

  const sidebarList = (
    <div className="flex h-full flex-col">
      <div className="space-y-2 border-b border-[var(--border)] p-3">
        <button
          type="button"
          onClick={handleNewConversation}
          className="rc-pressable inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)]"
        >
          <MessageSquarePlus className="h-3.5 w-3.5 text-[var(--accent)]" aria-hidden="true" />
          New conversation
        </button>

        <div className="relative">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-secondary)]"
            aria-hidden="true"
          />
          <input
            type="text"
            value={sidebarSearch}
            onChange={(e) => setSidebarSearch(e.target.value)}
            placeholder="Search conversations…"
            aria-label="Search conversations"
            className="w-full rounded-lg border border-[var(--border)] bg-[var(--bg-card)] py-1.5 pl-8 pr-2.5 text-xs text-[var(--text-primary)] placeholder:text-[var(--text-secondary)]"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {filteredSessions.length === 0 ? (
          <p className="p-3 text-xs text-[var(--text-secondary)]">
            {sessions.length === 0 ? "No saved conversations yet." : "No matching conversations."}
          </p>
        ) : (
          filteredSessions.map((s) => {
            const isActive = s.conversationId === activeConversationId;
            const isEditing = editingCid === s.conversationId;
            return (
              <div
                key={s.conversationId}
                className={`group flex items-center justify-between gap-1 rounded-lg px-2.5 py-2 text-xs transition-colors ${
                  isActive
                    ? "bg-[var(--bg-card)] border border-[var(--border-strong)] font-medium text-[var(--text-primary)] shadow-[var(--shadow-subtle)]"
                    : "hover:bg-[var(--bg-card)]/70 text-[var(--text-secondary)]"
                }`}
              >
                {isEditing ? (
                  <form
                    className="flex flex-1 items-center gap-1"
                    onSubmit={(e) => {
                      e.preventDefault();
                      renameSession(s.conversationId, editingTitle);
                      setEditingCid(null);
                    }}
                  >
                    <input
                      type="text"
                      value={editingTitle}
                      onChange={(e) => setEditingTitle(e.target.value)}
                      aria-label="Conversation title"
                      autoFocus
                      onKeyDown={(e) => {
                        if (e.key === "Escape") setEditingCid(null);
                      }}
                      className="min-w-0 flex-1 rounded border border-[var(--accent)] bg-[var(--bg-main)] px-1.5 py-0.5 text-xs text-[var(--text-primary)]"
                    />
                    <button type="submit" className="p-0.5 text-[var(--verified)]" aria-label="Save title">
                      <Check className="h-3.5 w-3.5" />
                    </button>
                    <button type="button" onClick={() => setEditingCid(null)} className="p-0.5 text-[var(--text-secondary)]" aria-label="Cancel rename">
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </form>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => handleSelectSession(s.conversationId)}
                      className="min-w-0 flex-1 truncate text-left"
                    >
                      {s.title}
                    </button>
                    <div className="flex shrink-0 items-center opacity-100 md:opacity-0 md:group-hover:opacity-100 md:focus-within:opacity-100 transition-opacity">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingCid(s.conversationId);
                          setEditingTitle(s.title);
                        }}
                        className="rounded p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                        aria-label={`Rename conversation ${s.title}`}
                      >
                        <Pencil className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteSession(s.conversationId, s.sessionToken)}
                        className="rounded p-1 text-[var(--text-secondary)] hover:text-[var(--danger)]"
                        aria-label={`Delete conversation ${s.title}`}
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  </>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );

  return (
    <div className="mx-auto flex h-[calc(100vh-3.5rem)] max-w-7xl overflow-hidden border-x border-[var(--border)] bg-[var(--bg-main)]">
      {/* Desktop Conversation Sidebar (~252px) */}
      <AnimatePresence initial={false}>
        {sidebarOpen && (
          <motion.aside
            initial={{ width: 0, opacity: 0 }}
            animate={{ width: 252, opacity: 1 }}
            exit={{ width: 0, opacity: 0 }}
            transition={{ duration: MOTION_DURATIONS.panel, ease: MOTION_EASE }}
            className="hidden md:flex shrink-0 overflow-hidden border-r border-[var(--border)] bg-[var(--bg-secondary)] flex-col"
            aria-label="Conversation history"
          >
            <div className="w-[252px] h-full">{sidebarList}</div>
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

      {/* Centered Editorial Shopping Conversation Area */}
      <section className="relative flex min-w-0 flex-1 flex-col bg-[var(--bg-main)]" aria-label="Shopping assistant chat">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => {
                if (window.innerWidth < 768) {
                  setMobileSidebarOpen((v) => !v);
                } else {
                  setSidebarOpen(!sidebarOpen);
                }
              }}
              className="rc-pressable rounded-lg border border-[var(--border)] bg-[var(--bg-card)] p-1.5 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              aria-label="Toggle conversation sidebar"
            >
              <PanelLeft className="h-4 w-4" />
            </button>
            <span className="font-display text-sm font-semibold text-[var(--text-primary)]">Shopping Assistant</span>
          </div>

          <div className="flex items-center gap-2">
            <div
              className="inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] p-0.5 text-[11px]"
              role="group"
              aria-label="Response presentation speed"
            >
              {SPEED_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setResponseSpeed(opt.value)}
                  className={`rounded-md px-2 py-0.5 font-medium transition-colors ${
                    responseSpeed === opt.value
                      ? "bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-subtle)]"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Centered Messages Viewport */}
        <div
          ref={scrollViewportRef}
          onScroll={handleViewportScroll}
          className="flex-1 overflow-y-auto px-4 py-6 sm:px-8"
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
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-secondary)] px-3 py-1 text-xs font-medium text-[var(--accent)]">
                  <BrandLogo className="h-3.5 w-3.5" />
                  RealityCheck · Grounded Shopping Assistant
                </span>
                <h1 className="rc-page-heading text-[var(--text-primary)]">What are you looking for?</h1>
                <p className="rc-supporting-text text-[var(--text-secondary)]">
                  Ask in English or Hinglish. Prices, specifications, and store policy rules are checked against our
                  official catalogue before display.
                </p>
              </div>
              <motion.div
                variants={cardStaggerContainer}
                initial="hidden"
                animate="visible"
                className="grid gap-3 sm:grid-cols-2"
              >
                {SUGGESTED_PROMPTS.map((sp) => (
                  <motion.button
                    key={sp.query}
                    variants={cardStaggerItem}
                    type="button"
                    onClick={() => void sendQuery(sp.query)}
                    className="rc-pressable rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-4 text-left shadow-[var(--shadow-subtle)] hover:border-[var(--accent)] transition-colors"
                  >
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--accent)]">
                      {sp.label}
                    </span>
                    <p className="mt-1 rc-supporting-text font-medium text-[var(--text-primary)]">{sp.query}</p>
                  </motion.button>
                ))}
              </motion.div>
            </motion.div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-8 pb-4">
              {messages.map((m) => {
                const qid = m.questionId;
                const isLiveStreaming = liveStreamingQid === qid && !completedQids[qid];
                const isRevealed = Boolean(completedQids[qid]) || !m.animateInSession;
                const ver = m.diagnostics?.verification ?? m.verification ?? null;

                const messageSync = validateResponseEvidenceSync({
                  conversationId: m.conversationId,
                  activeConversationId,
                  turn: m.turn,
                  messageId: m.messageId,
                  responseId: m.responseId,
                  userQuery: m.userQuery,
                  response: m.response,
                  recommendedProductIds: m.recommendedProductIds,
                  supportingProductIds: m.supportingProductIds,
                  verification: ver,
                });

                const hasCanonicalRecs =
                  m.response.action === "answer" &&
                  m.recommendedProductIds.length > 0 &&
                  messageSync.ok;
                const { displayText, hasCollapsedBulletList } = splitCanonicalRecommendationProse(
                  m.response.answer_text,
                  hasCanonicalRecs,
                );
                const showingRawText = Boolean(expandedRawTextQids[qid]);
                const effectiveMarkdown = showingRawText ? m.response.answer_text : displayText;
                const isInspectedMessage =
                  inspectedKey?.conversationId === m.conversationId &&
                  inspectedKey?.messageId === m.messageId &&
                  inspectedKey?.responseId === m.responseId &&
                  inspectorOpen;
                const isConversationalTurn =
                  messageSync.ok &&
                  (ver?.verification_scope === "conversational" || ver?.release_status === "NOT_APPLICABLE") &&
                  m.response.cited_product_ids.length === 0 &&
                  m.response.cited_policy_sections.length === 0 &&
                  m.response.stated_prices.length === 0 &&
                  m.response.stated_facts.length === 0;

                return (
                  <div key={`${m.conversationId}-${m.turn}-${m.messageId}`} className="space-y-4">
                    {/* User Query Bubble */}
                    <motion.div
                      variants={messageEntrance}
                      initial={m.animateInSession ? "hidden" : false}
                      animate="visible"
                      className="flex justify-end"
                    >
                      <div className="max-w-[82%] rounded-2xl bg-[var(--bg-secondary)] px-4 py-2.5 rc-conversation-text text-[var(--text-primary)]">
                        {m.userQuery}
                      </div>
                    </motion.div>

                    {/* Natural Editorial Assistant Response (not inside a heavy outer card) */}
                    <motion.article
                      variants={messageEntrance}
                      initial={m.animateInSession ? "hidden" : false}
                      animate="visible"
                      className="space-y-2.5"
                    >
                      {isConversationalTurn ? (
                        <div className="flex items-center gap-2">
                          <span className="flex h-6 w-6 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--accent)]">
                            <BrandLogo className="h-3.5 w-3.5" />
                          </span>
                          <span className="text-xs font-medium text-[var(--text-secondary)]">RealityCheck</span>
                        </div>
                      ) : (
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="flex h-6 w-6 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--accent)]">
                              <BrandLogo className="h-3.5 w-3.5" />
                            </span>
                            <FactGateBadge
                              verification={ver}
                              status={ver?.release_status ?? "UNAVAILABLE"}
                              syncResult={messageSync}
                              compact={false}
                            />
                          </div>
                          <span
                            className="rc-technical-meta text-[var(--text-secondary)]"
                            title="Backend retrieval and FactGate verification time (excludes client text reveal)"
                          >
                            {m.response.latency_ms} ms
                          </span>
                        </div>
                      )}

                      <div className="rc-conversation-text text-[var(--text-primary)] pl-0 sm:pl-8">
                        <ProgressiveMarkdown
                          text={effectiveMarkdown}
                          animate={Boolean(m.animateInSession) && !showingRawText}
                          speed={responseSpeed}
                          revealedComplete={isRevealed || showingRawText}
                          paused={isLiveStreaming && revealPaused}
                          onRevealProgress={handleRevealProgress}
                          onRevealComplete={() => {
                            setCompletedQids((c) => ({ ...c, [qid]: true }));
                            setLiveStreamingQid((cur) => (cur === qid ? null : cur));
                            setRevealPaused(false);
                          }}
                        />

                        {hasCollapsedBulletList && isRevealed && (
                          <button
                            type="button"
                            onClick={() =>
                              setExpandedRawTextQids((cur) => ({ ...cur, [qid]: !showingRawText }))
                            }
                            className="mt-1.5 text-xs font-medium text-[var(--accent)] hover:underline"
                          >
                            {showingRawText ? "Hide full text listing" : "Show exact response text"}
                          </button>
                        )}

                        {isLiveStreaming && (
                          <div className="mt-2.5 flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
                            {revealPaused && <span className="text-[var(--warning)]">Presentation paused</span>}
                            <button
                              type="button"
                              onClick={() => handleSkipReveal(qid)}
                              className="rc-pressable inline-flex items-center gap-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)]"
                            >
                              <FastForward className="h-3 w-3" aria-hidden="true" />
                              Show complete response
                            </button>
                          </div>
                        )}

                        {/* Clarification quick-select chips */}
                        {isRevealed &&
                          m.response.action === "clarify" &&
                          m.pendingClarification?.options &&
                          m.pendingClarification.options.length > 0 && (
                            <div className="mt-3 flex flex-wrap gap-2">
                              {m.pendingClarification.options.map((opt) => (
                                <button
                                  key={opt.product_id}
                                  type="button"
                                  onClick={() => void sendQuery(opt.product_id)}
                                  className="rc-pressable rounded-lg border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-xs font-medium hover:border-[var(--accent)]"
                                >
                                  {opt.product_id} · ₹{opt.price_inr}
                                </button>
                              ))}
                            </div>
                          )}

                        {/* One canonical product card presentation when answer carries products */}
                        {isRevealed &&
                          m.response.action === "answer" &&
                          m.response.cited_product_ids.length > 0 && (
                            <ChatRecommendationStrip
                              productIds={m.response.cited_product_ids}
                              animate={Boolean(m.animateInSession)}
                              columns={inspectorOpen || m.response.cited_product_ids.length <= 2 ? 2 : 3}
                              onInspectProduct={(pid) => handleOpenEvidence(m, { kind: "product", id: pid })}
                            />
                          )}

                        {/* Citations, View Evidence, Copy & Retry bar (minimal controls on pure conversational turns) */}
                        {isRevealed && isConversationalTurn && (
                          <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-secondary)]">
                            <MessageFeedbackBar
                              conversationId={m.conversationId}
                              sessionToken={activeSession?.sessionToken ?? null}
                              messageId={m.messageId}
                              questionId={m.questionId}
                              userQuery={m.userQuery}
                              action={m.response.action}
                              answerExcerpt={m.response.answer_text}
                              reasonCode={m.reasonCode ?? m.diagnostics?.reason_code ?? null}
                              citedProductIds={m.response.cited_product_ids}
                              citedPolicySections={m.response.cited_policy_sections}
                              absentProductTerm={m.absentProductTerm ?? null}
                              isConversationalTurn
                              existingFeedback={feedbackByMessageId[m.messageId] ?? null}
                              onFeedbackSaved={(fi) =>
                                setFeedbackByMessageId((prev) => ({ ...prev, [fi.message_id]: fi }))
                              }
                            />
                            <button
                              type="button"
                              onClick={() => void handleCopy(qid, m.response.answer_text)}
                              className="rc-pressable inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
                              aria-label="Copy assistant response"
                            >
                              {copiedQid === qid ? <Check className="h-3.5 w-3.5 text-[var(--verified)]" /> : <Copy className="h-3.5 w-3.5" />}
                              {copiedQid === qid ? "Copied" : "Copy"}
                            </button>
                          </div>
                        )}
                        {isRevealed && !isConversationalTurn && (
                          <div className="mt-3.5 space-y-2.5 border-t border-[var(--border)] pt-2.5">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => {
                                    if (isInspectedMessage) {
                                      setInspectorOpen(false);
                                    } else {
                                      handleOpenEvidence(m, null);
                                    }
                                  }}
                                  className={`rc-pressable inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                                    isInspectedMessage
                                      ? "border-[var(--accent)] bg-[var(--accent-subtle)] text-[var(--accent)]"
                                      : "border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]"
                                  }`}
                                >
                                  <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                                  View Evidence
                                </button>

                                {m.supportingProductIds.map((pid) => (
                                  <CitationPill
                                    key={pid}
                                    kind="product"
                                    id={pid}
                                    active={
                                      isInspectedMessage &&
                                      selectedCitation?.kind === "product" &&
                                      selectedCitation.id === pid
                                    }
                                    onInspect={() => handleOpenEvidence(m, { kind: "product", id: pid })}
                                  />
                                ))}

                                {m.response.cited_policy_sections.map((sec) => (
                                  <CitationPill
                                    key={sec}
                                    kind="policy"
                                    id={sec}
                                    active={
                                      isInspectedMessage &&
                                      selectedCitation?.kind === "policy" &&
                                      selectedCitation.id === sec
                                    }
                                    onInspect={() => handleOpenEvidence(m, { kind: "policy", id: sec })}
                                  />
                                ))}
                              </div>

                              <div className="flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                                <button
                                  type="button"
                                  onClick={() => void handleCopy(qid, m.response.answer_text)}
                                  className="rc-pressable inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
                                  aria-label="Copy assistant response"
                                >
                                  {copiedQid === qid ? <Check className="h-3.5 w-3.5 text-[var(--verified)]" /> : <Copy className="h-3.5 w-3.5" />}
                                  {copiedQid === qid ? "Copied" : "Copy"}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => void sendQuery(m.userQuery, true)}
                                  className="rc-pressable inline-flex items-center gap-1 rounded-md px-2 py-1 hover:bg-[var(--bg-secondary)] hover:text-[var(--text-primary)]"
                                  title="Rerun this query in a clean verification thread"
                                >
                                  <RotateCcw className="h-3.5 w-3.5" />
                                  Rerun
                                </button>
                              </div>
                            </div>

                            <MessageFeedbackBar
                              conversationId={m.conversationId}
                              sessionToken={activeSession?.sessionToken ?? null}
                              messageId={m.messageId}
                              questionId={m.questionId}
                              userQuery={m.userQuery}
                              action={m.response.action}
                              answerExcerpt={m.response.answer_text}
                              reasonCode={m.reasonCode ?? m.diagnostics?.reason_code ?? null}
                              citedProductIds={m.response.cited_product_ids}
                              citedPolicySections={m.response.cited_policy_sections}
                              absentProductTerm={m.absentProductTerm ?? null}
                              existingFeedback={feedbackByMessageId[m.messageId] ?? null}
                              onFeedbackSaved={(fi) =>
                                setFeedbackByMessageId((prev) => ({ ...prev, [fi.message_id]: fi }))
                              }
                            />
                          </div>
                        )}
                      </div>
                    </motion.article>
                  </div>
                );
              })}

              {/* Processing Indicator */}
              {loading && (
                <motion.div
                  variants={messageEntrance}
                  initial="hidden"
                  animate="visible"
                  className="space-y-3"
                >
                  {pendingUserQuery && (
                    <div className="flex justify-end">
                      <div className="max-w-[82%] rounded-2xl bg-[var(--bg-secondary)] px-4 py-2.5 rc-conversation-text text-[var(--text-primary)]">
                        {pendingUserQuery}
                      </div>
                    </div>
                  )}
                  <div className="flex items-center gap-3 pl-0 sm:pl-8 text-xs text-[var(--text-secondary)]">
                    <span className="flex h-6 w-6 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--accent)]">
                      <BrandLogo className="h-3.5 w-3.5" />
                    </span>
                    <span>Checking official catalogue, store policies, and FactGate…</span>
                    <span className="inline-flex items-center gap-1" aria-hidden="true">
                      <span className="rc-dot-1 h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
                      <span className="rc-dot-2 h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
                      <span className="rc-dot-3 h-1.5 w-1.5 rounded-full bg-[var(--accent)]" />
                    </span>
                  </div>
                </motion.div>
              )}

              {errorMsg && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--danger)]/30 bg-[var(--danger-bg)] p-3.5 text-xs text-[var(--danger)]">
                  <span>{errorMsg}</span>
                  {lastFailedQuery && (
                    <button
                      type="button"
                      onClick={() => void sendQuery(lastFailedQuery)}
                      className="rc-pressable inline-flex items-center gap-1 rounded-lg border border-[var(--danger)]/40 bg-[var(--bg-card)] px-2.5 py-1 font-medium text-[var(--danger)]"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Retry
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Floating Scroll-to-Bottom Button */}
        <AnimatePresence>
          {showScrollDown && (
            <motion.button
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 8 }}
              transition={{ duration: MOTION_DURATIONS.micro }}
              type="button"
              onClick={() => scrollToBottom(true)}
              className="rc-pressable absolute bottom-24 right-6 z-20 inline-flex items-center gap-1 rounded-full border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] shadow-[var(--shadow-elevated)] hover:border-[var(--accent)]"
              aria-label="Scroll to latest message"
            >
              <ArrowDown className="h-3.5 w-3.5" />
              Latest
            </motion.button>
          )}
        </AnimatePresence>

        {/* ChatGPT-Inspired Sticky Composer */}
        <div className="border-t border-[var(--border)] bg-[var(--bg-main)] px-4 py-3 sm:px-8">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendQuery(input);
            }}
            className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)] px-3 py-2 shadow-[var(--shadow-subtle)] focus-within:border-[var(--accent)] transition-colors"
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
              placeholder="Ask about products, prices, specs, comparisons, or store policies…"
              className="min-h-[40px] max-h-40 flex-1 resize-none bg-transparent px-1.5 py-2 rc-conversation-text text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] focus:outline-none"
            />
            {stopActive ? (
              <button
                type="button"
                onClick={handleStopAction}
                className="rc-pressable inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl border border-[var(--danger)]/40 bg-[var(--danger-bg)] px-3 text-xs font-medium text-[var(--danger)]"
                aria-label={loading ? "Cancel request" : "Stop response presentation"}
              >
                <Square className="h-3.5 w-3.5" />
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                aria-label="Send message"
                className="rc-pressable inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)] disabled:opacity-40"
              >
                <ArrowUp className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
          </form>
        </div>
      </section>

      {/* Desktop Evidence Inspector Panel (Closed by Default, Right Drawer) */}
      <AnimatePresence initial={false}>
        {inspectorOpen && (
          <motion.aside
            variants={panelSlideRight}
            initial="hidden"
            animate="visible"
            exit="exit"
            className="hidden md:block w-88 shrink-0 border-l border-[var(--border)] bg-[var(--bg-secondary)]"
            aria-label="Evidence inspector"
          >
            <EvidenceInspector
              selected={selectedInspected}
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
              className="h-[82vh] w-full rounded-t-2xl bg-[var(--bg-secondary)] shadow-xl"
            >
              <EvidenceInspector
                selected={selectedInspected}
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
