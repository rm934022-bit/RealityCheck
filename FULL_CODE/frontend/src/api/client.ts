import { useUIStore } from "@/store/useUIStore";
import type {
  AdminAuditListResponse,
  AdminDashboardStatsResponse,
  AdminProductCreatePayload,
  AdminProductMutationResponse,
  AdminProductUpdatePayload,
  AdminSchemaResponse,
  AdminSessionResponse,
  AssistantTurnResult,
  CatalogueModeStatusResponse,
  CategoriesResponse,
  ConversationCreateResponse,
  ConversationMessagesResponse,
  ConversationState,
  DecisionStatusResponse,
  EvaluationComparisonResponse,
  EvaluationFailuresResponse,
  EvaluationRunsResponse,
  EvaluationSummaryResponse,
  FactGateVerifyRequest,
  FactGateVerifyResponse,
  FeedbackAuditEntry,
  FeedbackCategory,
  FeedbackCreatePayload,
  FeedbackCreateResponse,
  FeedbackListResponse,
  FeedbackRecord,
  FeedbackSentiment,
  FeedbackSessionListResponse,
  FeedbackStatsSummary,
  FeedbackStatus,
  LLMStatusResponse,
  PaginatedProductsResponse,
  PolicyListResponse,
  PolicySection,
  ProductOut,
  ReadyResponse,
  RetrievalResult,
  RetrievalStatusResponse,
  SandboxResetResponse,
  SandboxSyncStatus,
  StockStatus,
  VerificationStatusResponse,
} from "@/api/types";

const BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "/api/v1";

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const url = `${BASE_URL}${path}`;
  const { catalogueMode, adminToken } = useUIStore.getState();
  const headers = new Headers(options.headers);
  if (!headers.has("X-RealityCheck-Catalogue-Mode")) {
    headers.set("X-RealityCheck-Catalogue-Mode", catalogueMode);
  }
  const isAdminRoute = path.startsWith("/admin");
  if (isAdminRoute) {
    headers.set("X-Admin-CSRF", "1");
    if (adminToken && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${adminToken}`);
    }
  }
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(url, {
    ...options,
    headers,
    credentials: isAdminRoute ? "include" : options.credentials,
  });
  if (!res.ok) {
    let code = `HTTP_${res.status}`;
    let message = res.statusText || "Request failed";
    let details: Record<string, unknown> = {};
    try {
      const body = await res.json();
      if (body?.error) {
        code = body.error.code || code;
        message = body.error.message || message;
        details = body.error.details || {};
      } else if (body?.detail) {
        message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // keep HTTP fallback message
    }
    throw new ApiError(res.status, code, message, details);
  }
  return (await res.json()) as T;
}

export interface ProductListParams {
  limit?: number;
  offset?: number;
  category?: string;
  sub_category?: string;
  brand?: string;
  min_price?: number;
  max_price?: number;
  stock_status?: StockStatus;
  orderable_only?: boolean;
  min_rating?: number;
  sort_by?: "product_id" | "price_inr" | "mrp_inr" | "rating" | "review_count" | "title";
  sort_dir?: "asc" | "desc";
}

export const api = {
  getReady: (signal?: AbortSignal) => apiFetch<ReadyResponse>("/ready", { signal }),
  getRetrievalStatus: (signal?: AbortSignal) => apiFetch<RetrievalStatusResponse>("/retrieval/status", { signal }),
  getDecisionStatus: (signal?: AbortSignal) => apiFetch<DecisionStatusResponse>("/decision/status", { signal }),
  getVerificationStatus: (signal?: AbortSignal) =>
    apiFetch<VerificationStatusResponse>("/verification/status", { signal }),
  getLlmStatus: (signal?: AbortSignal) => apiFetch<LLMStatusResponse>("/llm/status", { signal }),
  warmup: () => apiFetch<{ warmup_latency_ms: number }>("/warmup", { method: "POST" }),

  getCategories: (signal?: AbortSignal) => apiFetch<CategoriesResponse>("/categories", { signal }),

  listProducts: (params: ProductListParams, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") {
        qs.set(k, String(v));
      }
    });
    return apiFetch<PaginatedProductsResponse>(`/products?${qs.toString()}`, { signal });
  },

  searchProductsHybrid: (
    payload: { query: string; limit?: number; constraints?: Record<string, unknown> },
    signal?: AbortSignal,
  ) =>
    apiFetch<RetrievalResult>("/retrieval/products", {
      method: "POST",
      body: JSON.stringify({
        query: payload.query,
        limit: payload.limit ?? 20,
        mode: "hybrid_constrained",
        auto_extract_constraints: true,
        constraints: payload.constraints ?? null,
      }),
      signal,
    }),

  getProduct: (productId: string, signal?: AbortSignal) =>
    apiFetch<ProductOut>(`/products/${encodeURIComponent(productId)}`, { signal }),

  listPolicies: (signal?: AbortSignal) => apiFetch<PolicyListResponse>("/policies", { signal }),
  getPolicySection: (sectionId: string, signal?: AbortSignal) =>
    apiFetch<PolicySection>(`/policies/${encodeURIComponent(sectionId)}`, { signal }),

  createConversation: (conversationId?: string) =>
    apiFetch<ConversationCreateResponse>("/conversations", {
      method: "POST",
      body: JSON.stringify(conversationId ? { conversation_id: conversationId } : {}),
    }),

  getConversation: (conversationId: string, sessionToken?: string | null, signal?: AbortSignal) =>
    apiFetch<ConversationState>(`/conversations/${encodeURIComponent(conversationId)}`, {
      headers: sessionToken ? { "X-Session-Token": sessionToken } : {},
      signal,
    }),

  getConversationMessages: (conversationId: string, sessionToken?: string | null, signal?: AbortSignal) =>
    apiFetch<ConversationMessagesResponse>(`/conversations/${encodeURIComponent(conversationId)}/messages`, {
      headers: sessionToken ? { "X-Session-Token": sessionToken } : {},
      signal,
    }),

  deleteConversation: (conversationId: string, sessionToken?: string | null) =>
    apiFetch<{ conversation_id: string; deleted: boolean }>(
      `/conversations/${encodeURIComponent(conversationId)}`,
      {
        method: "DELETE",
        headers: sessionToken ? { "X-Session-Token": sessionToken } : {},
      },
    ),

  sendChatTurn: (
    payload: {
      query: string;
      conversation_id?: string;
      turn?: number;
      use_optional_llm?: boolean;
    },
    sessionToken?: string | null,
    signal?: AbortSignal,
  ) =>
    apiFetch<AssistantTurnResult>("/chat", {
      method: "POST",
      headers: sessionToken ? { "X-Session-Token": sessionToken } : {},
      body: JSON.stringify(payload),
      signal,
    }),

  verifyFactGate: (payload: FactGateVerifyRequest, signal?: AbortSignal) =>
    apiFetch<FactGateVerifyResponse>("/verification/verify", {
      method: "POST",
      body: JSON.stringify(payload),
      signal,
    }),

  getEvaluationSummary: (signal?: AbortSignal) => apiFetch<EvaluationSummaryResponse>("/evaluation/summary", { signal }),
  getEvaluationRuns: (signal?: AbortSignal) => apiFetch<EvaluationRunsResponse>("/evaluation/runs", { signal }),
  getEvaluationRun: (runId: string, signal?: AbortSignal) =>
    apiFetch<Record<string, unknown>>(`/evaluation/runs/${encodeURIComponent(runId)}`, { signal }),
  getEvaluationComparison: (signal?: AbortSignal) =>
    apiFetch<EvaluationComparisonResponse>("/evaluation/comparison", { signal }),
  getEvaluationFailures: (signal?: AbortSignal) =>
    apiFetch<EvaluationFailuresResponse>("/evaluation/failures", { signal }),

  submitFeedback: (payload: FeedbackCreatePayload, sessionToken?: string | null) =>
    apiFetch<FeedbackCreateResponse>("/feedback", {
      method: "POST",
      headers: sessionToken ? { "X-Session-Token": sessionToken } : {},
      body: JSON.stringify(payload),
    }),
  listSessionFeedback: (
    conversationId: string,
    sessionToken?: string | null,
    signal?: AbortSignal,
  ) =>
    apiFetch<FeedbackSessionListResponse>(
      `/feedback/session?conversation_id=${encodeURIComponent(conversationId)}`,
      {
        headers: sessionToken ? { "X-Session-Token": sessionToken } : {},
        signal,
      },
    ),

  getModeStatus: (signal?: AbortSignal) =>
    apiFetch<CatalogueModeStatusResponse>("/mode", { signal }),

  admin: {
    getSession: (signal?: AbortSignal) => apiFetch<AdminSessionResponse>("/admin/auth/session", { signal }),
    login: (payload: { username: string; password: string }) =>
      apiFetch<AdminSessionResponse>("/admin/auth/login", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    logout: () => apiFetch<AdminSessionResponse>("/admin/auth/logout", { method: "POST" }),
    getDashboard: (signal?: AbortSignal) => apiFetch<AdminDashboardStatsResponse>("/admin/dashboard", { signal }),
    getSchema: (signal?: AbortSignal) => apiFetch<AdminSchemaResponse>("/admin/schema/attributes", { signal }),
    listProducts: (
      params: {
        limit?: number;
        offset?: number;
        q?: string;
        category?: string;
        sub_category?: string;
        brand?: string;
        stock_status?: StockStatus;
        sort_by?: "product_id" | "price_inr" | "mrp_inr" | "rating" | "review_count" | "title";
        sort_dir?: "asc" | "desc";
      },
      signal?: AbortSignal,
    ) => {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
      });
      return apiFetch<PaginatedProductsResponse>(`/admin/products?${qs.toString()}`, { signal });
    },
    getProduct: (productId: string, signal?: AbortSignal) =>
      apiFetch<ProductOut>(`/admin/products/${encodeURIComponent(productId)}`, { signal }),
    createProduct: (payload: AdminProductCreatePayload) =>
      apiFetch<AdminProductMutationResponse>("/admin/products", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    updateProduct: (productId: string, payload: AdminProductUpdatePayload) =>
      apiFetch<AdminProductMutationResponse>(`/admin/products/${encodeURIComponent(productId)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      }),
    updateStock: (productId: string, payload: { stock_status: StockStatus; reason?: string }) =>
      apiFetch<AdminProductMutationResponse>(`/admin/products/${encodeURIComponent(productId)}/stock`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    bulkUpdateStock: (payload: { product_ids: string[]; stock_status: StockStatus; reason?: string }) =>
      apiFetch<AdminProductMutationResponse>("/admin/inventory/bulk-stock", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    deleteProduct: (productId: string) =>
      apiFetch<AdminProductMutationResponse>(`/admin/products/${encodeURIComponent(productId)}`, {
        method: "DELETE",
      }),
    listAudit: (
      params: { limit?: number; offset?: number; action?: string; product_id?: string; q?: string },
      signal?: AbortSignal,
    ) => {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
      });
      return apiFetch<AdminAuditListResponse>(`/admin/audit?${qs.toString()}`, { signal });
    },
    restoreAudit: (auditId: number) =>
      apiFetch<AdminProductMutationResponse>(`/admin/audit/${auditId}/restore`, { method: "POST" }),
    getIndexStatus: (signal?: AbortSignal) => apiFetch<SandboxSyncStatus>("/admin/index-status", { signal }),
    rebuildIndexes: () => apiFetch<SandboxSyncStatus>("/admin/index-rebuild", { method: "POST" }),
    resetSandbox: (clearConversations = false) =>
      apiFetch<SandboxResetResponse>("/admin/sandbox/reset", {
        method: "POST",
        body: JSON.stringify({ confirm: true, clear_conversations: clearConversations }),
      }),
    getFeedbackSummary: (signal?: AbortSignal) =>
      apiFetch<FeedbackStatsSummary>("/admin/feedback/summary", { signal }),
    listFeedback: (
      params: {
        limit?: number;
        offset?: number;
        status?: FeedbackStatus;
        category?: FeedbackCategory;
        sentiment?: FeedbackSentiment;
        q?: string;
      },
      signal?: AbortSignal,
    ) => {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
      });
      return apiFetch<FeedbackListResponse>(`/admin/feedback?${qs.toString()}`, { signal });
    },
    getFeedbackDetail: (feedbackId: string, signal?: AbortSignal) =>
      apiFetch<FeedbackRecord>(`/admin/feedback/${encodeURIComponent(feedbackId)}`, { signal }),
    updateFeedbackStatus: (
      feedbackId: string,
      payload: { status: FeedbackStatus; admin_notes?: string | null },
    ) =>
      apiFetch<FeedbackRecord>(`/admin/feedback/${encodeURIComponent(feedbackId)}`, {
        method: "PATCH",
        body: JSON.stringify(payload),
      }),
    listFeedbackAudit: (limit = 50, signal?: AbortSignal) =>
      apiFetch<FeedbackAuditEntry[]>(`/admin/feedback/audit?limit=${limit}`, { signal }),
  },
};
