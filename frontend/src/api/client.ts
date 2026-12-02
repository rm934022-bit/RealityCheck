import type {
  ChatResponse,
  ConversationDetail,
  ConversationSummary,
  EvaluationRunResponse,
  HealthResponse,
  PolicySection,
  ProductDetailResponse,
  ProductsListResponse,
} from "../types/api";

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed with status ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/api/health");
}

export interface ProductQueryParams {
  q?: string;
  category?: string;
  min_price?: number;
  max_price?: number;
  in_stock?: boolean;
  color?: string;
  material?: string;
  brand?: string;
  size?: string;
  min_rating?: number;
  sort?: string;
  page?: number;
  page_size?: number;
}

export function fetchProducts(params: ProductQueryParams = {}): Promise<ProductsListResponse> {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  });
  const qs = sp.toString();
  return apiFetch<ProductsListResponse>(`/api/products${qs ? `?${qs}` : ""}`);
}

export function fetchProductDetail(productId: string): Promise<ProductDetailResponse> {
  return apiFetch<ProductDetailResponse>(`/api/products/${encodeURIComponent(productId)}`);
}

export function fetchPolicies(): Promise<{
  policy_label: string;
  is_demonstration: boolean;
  sections: PolicySection[];
}> {
  return apiFetch("/api/policies");
}

export function sendChatMessage(payload: {
  message: string;
  conversation_id?: string | null;
  reset_constraints?: boolean;
  remove_constraint_key?: string | null;
}): Promise<ChatResponse> {
  return apiFetch<ChatResponse>("/api/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchConversations(): Promise<{ conversations: ConversationSummary[] }> {
  return apiFetch("/api/conversations");
}

export function fetchConversationDetail(conversationId: string): Promise<ConversationDetail> {
  return apiFetch(`/api/conversations/${encodeURIComponent(conversationId)}`);
}

export function deleteConversation(conversationId: string): Promise<{ status: string }> {
  return apiFetch(`/api/conversations/${encodeURIComponent(conversationId)}`, {
    method: "DELETE",
  });
}

export function fetchLatestEvaluation(): Promise<EvaluationRunResponse> {
  return apiFetch<EvaluationRunResponse>("/api/evaluation/latest");
}

export function runEvaluation(): Promise<EvaluationRunResponse> {
  return apiFetch<EvaluationRunResponse>("/api/evaluation/run", {
    method: "POST",
  });
}

export function formatInr(amount: number): string {
  return `₹${amount.toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}
