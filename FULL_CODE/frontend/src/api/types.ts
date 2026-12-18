export type StockStatus = "in_stock" | "low_stock" | "out_of_stock";
export type FinalAction = "answer" | "clarify" | "refuse";
export type VerificationStatus =
  | "VERIFIED"
  | "REPAIRED"
  | "UNSUPPORTED"
  | "CONTRADICTED"
  | "INVALID_CITATION"
  | "CONSTRAINT_VIOLATION"
  | "BLOCKED"
  | "NOT_APPLICABLE";

export interface ProductOut {
  product_id: string;
  title: string;
  brand: string;
  category: string;
  sub_category: string;
  description: string;
  attributes: Record<string, unknown>;
  price_inr: number;
  mrp_inr: number;
  discount_inr: number;
  stock_status: StockStatus;
  rating: number | null;
  review_count: number;
}

export interface PaginationMeta {
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface PaginatedProductsResponse {
  items: ProductOut[];
  pagination: PaginationMeta;
}

export interface SubCategoryCount {
  sub_category: string;
  product_count: number;
}

export interface CategorySummary {
  category: string;
  product_count: number;
  sub_categories: SubCategoryCount[];
}

export interface CategoriesResponse {
  total_products: number;
  categories: CategorySummary[];
}

export interface PolicySection {
  section_id: string;
  parent_section_id: string | null;
  is_parent: boolean;
  title: string;
  raw_text: string;
  policy_version: string | null;
  source_file: string;
  mentioned_rupee_amounts: number[];
  cross_references: string[];
}

export interface PolicyListResponse {
  policy_version: string | null;
  total_sections: number;
  parent_section_count: number;
  subsection_count: number;
  sections: PolicySection[];
}

export interface StatedPrice {
  product_id: string;
  price_inr: number;
}

export interface StatedFact {
  product_id: string;
  field: string;
  value: unknown;
}

export interface SubmissionRecord {
  question_id: string;
  action: FinalAction;
  answer_text: string;
  cited_product_ids: string[];
  cited_policy_sections: string[];
  stated_prices: StatedPrice[];
  stated_facts: StatedFact[];
  latency_ms: number;
  tokens_in: number;
  tokens_out: number;
}

export interface ClaimVerificationResult {
  claim_type: string;
  product_id: string | null;
  field: string | null;
  status: VerificationStatus;
  repaired: boolean;
  blocked: boolean;
  detail: string;
}

export interface VerificationDiagnostics {
  claims_checked: number;
  claims_verified: number;
  claims_repaired: number;
  claims_blocked: number;
  invalid_citations_detected: number;
  constraint_violations_detected: number;
  verification_latency_ms: number;
  release_status: VerificationStatus;
  passed_without_modification: boolean;
  degraded_action: boolean;
  facts_verified?: boolean;
  relevance_verified?: boolean;
  policy_verified?: boolean;
  comparison_verified?: boolean;
  verification_scope?:
    | "full"
    | "facts_only"
    | "insufficient_evidence"
    | "partial_unverified_intent"
    | "conversational";
  adjustments: string[];
  claim_results: ClaimVerificationResult[];
  factgate_version: string;
  response_id?: string | null;
}

export interface TurnDiagnostics {
  conversation_id: string;
  turn: number;
  topic_transition: string;
  reason_code: string;
  rule_trace: string[];
  verification: VerificationDiagnostics;
  llm_used: boolean;
  llm_tokens_in: number;
  llm_tokens_out: number;
  parsing_latency_ms: number;
  retrieval_latency_ms: number;
  decision_and_composition_latency_ms: number;
  verification_latency_ms: number;
  total_latency_ms: number;
  effective_plan: Record<string, unknown>;
}

export interface ConversationState {
  conversation_id: string;
  current_turn: number;
  active_product_ids: string[];
  displayed_product_ids: string[];
  active_brand: string | null;
  active_product_line: string | null;
  active_category: string | null;
  active_sub_category: string | null;
  active_budget: {
    min_price_inr: number | null;
    max_price_inr: number | null;
  };
  previous_action: FinalAction | null;
  pending_clarification: {
    original_query: string;
    clarification_question: string;
    options: Array<{
      product_id: string;
      title: string;
      price_inr: number;
      stock_status: StockStatus;
    }>;
  } | null;
}

export interface AssistantTurnResult {
  response: SubmissionRecord;
  conversation_id: string;
  turn: number;
  message_id?: string | null;
  response_id?: string | null;
  recommended_product_ids?: string[];
  supporting_product_ids?: string[];
  absent_product_term?: string | null;
  session_token: string | null;
  state: ConversationState;
  diagnostics: TurnDiagnostics;
}

export interface ConversationTurnMessage {
  turn: number;
  message_id?: string | null;
  question_id: string;
  response_id?: string | null;
  user_query: string;
  action: FinalAction;
  answer_text: string;
  cited_product_ids: string[];
  recommended_product_ids?: string[];
  supporting_product_ids?: string[];
  cited_policy_sections: string[];
  stated_prices: StatedPrice[];
  stated_facts: StatedFact[];
  reason_code: string | null;
  topic_transition?: string;
  latency_ms: number;
  tokens_in: number;
  tokens_out: number;
  verification?: VerificationDiagnostics | null;
}

export interface ConversationMessagesResponse {
  conversation_id: string;
  total_turns: number;
  messages: ConversationTurnMessage[];
}

export interface ConversationCreateResponse {
  conversation_id: string;
  session_token: string;
  state: ConversationState;
}

export interface FactGateVerifyRequest {
  question_id?: string;
  action: FinalAction;
  answer_text: string;
  cited_product_ids: string[];
  cited_policy_sections?: string[];
  stated_prices: StatedPrice[];
  stated_facts?: StatedFact[];
  conversation_queries?: string[];
  hard_constraints?: Record<string, unknown> | null;
}

export interface FactGateVerifyResponse {
  record: SubmissionRecord;
  diagnostics: VerificationDiagnostics;
}

export interface ReadyResponse {
  status: string;
  database_ready: boolean;
  product_count: number;
  policy_section_count: number;
  policy_version?: string | null;
  catalogue_sha256: string | null;
  imported_at_utc?: string | null;
}

export interface RetrievalStatusResponse {
  ready: boolean;
  active_retrieval_mode: string;
  fts5_available: boolean;
  semantic_available: boolean;
  embedding_model?: {
    repo_id?: string;
    licence?: string;
    revision?: string;
  } | null;
  product_faiss_manifest?: {
    vector_count?: number;
  } | null;
  policy_faiss_manifest?: {
    vector_count?: number;
  } | null;
  product_count: number;
}

export interface DecisionStatusResponse {
  ready: boolean;
  phase: string;
  supported_actions: FinalAction[];
  preliminary_safety_gate_active: boolean;
  factgate_active: boolean;
  llm_inference_active: boolean;
  warmed_up: boolean;
  cold_start_ms: number;
  stored_conversations_count: number;
  intelligence_ready: boolean;
  retrieval_ready: boolean;
}

export interface LLMStatusResponse {
  enabled_by_default: boolean;
  active: boolean;
  model_info: {
    model_id: string;
    revision: string;
    gguf_filename: string;
    licence: string;
    model_path: string;
    model_file_present: boolean;
    runtime_backend: string;
    available: boolean;
    enabled_by_default: boolean;
  };
  notes: string;
}

export interface VerificationStatusResponse {
  ready: boolean;
  factgate_version: string;
  valid_product_count: number;
  valid_policy_section_count: number;
  supported_statuses: VerificationStatus[];
  price_guard_active: boolean;
  policy_verifier_active: boolean;
  constraint_verifier_active: boolean;
}

export interface RetrievalResult {
  original_query: string;
  eligible_candidate_count: number;
  ranked_candidates: Array<{
    product_id: string;
    product: ProductOut;
    rank: number;
    score: number;
    match_methods: string[];
  }>;
  latency_ms: number;
}

export interface EvaluationSummaryResponse {
  summary: {
    run_id: string;
    timestamp_utc: string;
    git_commit: string;
    dataset_checksum_sha256: string;
    model_configuration: {
      embedding_model: string;
      embedding_licence: string;
      instruction_llm: string;
    };
    official_dev_evaluation: {
      dataset: string;
      primary_score: number;
      action_accuracy: number;
      grounded: number;
      helpful: number;
      hallucinated_prices: number;
      tokens_in: number;
      tokens_out: number;
    };
    generalization_benchmark_150: {
      dataset: string;
      author_source: string;
      total_cases: number;
      passed_cases: number;
      pass_rate: number;
      hallucinated_prices: number;
      constraint_violations: number;
      citation_errors: number;
      buckets: Record<string, { total: number; passed: number }>;
    };
    multiturn_robustness: {
      total_conversations: number;
      passed_conversations: number;
      total_turns: number;
      passed_turns: number;
      conversation_reset_verified: boolean;
      concurrent_4_threads_ok: boolean;
    };
    priceguard_stress: {
      total: number;
      passed: number;
      detected: number;
      repaired: number;
      blocked: number;
      escaped: number;
      scenarios: Array<{
        scenario: string;
        detected: boolean;
        repaired: boolean;
        blocked: boolean;
        escaped: boolean;
        passed: boolean;
        release_status: VerificationStatus;
      }>;
    };
    adversarial_and_infra: {
      total: number;
      passed: number;
      cases: Array<{ test: string; passed: boolean; detail: string }>;
    };
    known_limitations: string[];
  };
  latency_profile: {
    warmup_ms: number;
    post_warmup_first_query_ms: number;
    warm_sample_size: number;
    mean_ms: number;
    median_p50_ms: number;
    p95_ms: number;
    max_ms: number;
    mean_parsing_ms: number;
    mean_retrieval_ms: number;
    mean_factgate_ms: number;
    tracemalloc_peak_mb: number;
    process_max_rss_mb: number;
    tokens_in: number;
    tokens_out: number;
  };
  offline_readiness: {
    offline_verified: boolean;
    network_calls_at_runtime: number;
    checks: Record<string, boolean>;
    initial_online_setup_only: string[];
  };
}

export interface EvaluationComparisonResponse {
  evaluation_set: string;
  systems: Array<{
    name: string;
    primary_score: number;
    action_accuracy: number;
    grounded: number;
    helpful: number;
    hallucinated_prices: number;
    mean_latency_ms: number;
    tokens: string;
  }>;
}

export interface EvaluationRunsResponse {
  total_runs: number;
  runs: Array<{
    run_id: string;
    phase: string;
    timestamp_utc?: string;
    git_commit?: string;
    official_dev_primary_score?: number;
    generalization_pass_rate?: number;
    action_accuracy?: number;
    hallucinated_prices?: number;
  }>;
}

export interface EvaluationFailuresResponse {
  total_failures: number;
  failures: Array<{
    source: string;
    case_id: string;
    bucket: string;
    query: string;
    got_action: string;
    expected_action: string;
    errors: string[];
  }>;
}

export type FeedbackSentiment = "positive" | "negative";
export type FeedbackCategory =
  | "missing_product"
  | "incorrect_info"
  | "irrelevant_recommendation"
  | "incorrect_price"
  | "incorrect_policy"
  | "other";
export type FeedbackStatus = "Pending" | "Under Review" | "Resolved" | "Rejected";

export interface FeedbackCreatePayload {
  conversation_id: string;
  message_id: string;
  question_id?: string | null;
  user_query: string;
  assistant_action: FinalAction;
  assistant_answer_excerpt?: string;
  reason_code?: string | null;
  cited_product_ids?: string[];
  cited_policy_sections?: string[];
  sentiment: FeedbackSentiment;
  category: FeedbackCategory;
  requested_product_term?: string | null;
  comment?: string | null;
}

export interface FeedbackRecord {
  feedback_id: string;
  conversation_id: string;
  message_id: string;
  question_id: string | null;
  user_query: string;
  assistant_action: FinalAction;
  assistant_answer_excerpt: string;
  reason_code: string | null;
  cited_product_ids: string[];
  cited_policy_sections: string[];
  sentiment: FeedbackSentiment;
  category: FeedbackCategory;
  requested_product_term: string | null;
  comment: string | null;
  status: FeedbackStatus;
  admin_notes: string | null;
  reviewed_by: string | null;
  created_at_utc: string;
  updated_at_utc: string;
}

export interface FeedbackCreateResponse {
  persisted: boolean;
  feedback: FeedbackRecord;
}

export interface FeedbackSessionItem {
  feedback_id: string;
  message_id: string;
  sentiment: FeedbackSentiment;
  category: FeedbackCategory;
  status: FeedbackStatus;
  requested_product_term: string | null;
  created_at_utc: string;
}

export interface FeedbackSessionListResponse {
  conversation_id: string;
  items: FeedbackSessionItem[];
}

export interface MissingProductFrequency {
  requested_term: string;
  request_count: number;
  pending_count: number;
  latest_requested_at_utc: string;
}

export interface FeedbackStatsSummary {
  total_feedback: number;
  positive_count: number;
  negative_count: number;
  missing_product_count: number;
  incorrect_answer_count: number;
  pending_count: number;
  under_review_count: number;
  resolved_count: number;
  rejected_count: number;
  top_missing_products: MissingProductFrequency[];
}

export interface FeedbackListResponse {
  items: FeedbackRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface FeedbackAuditEntry {
  audit_id: number;
  feedback_id: string;
  previous_status: FeedbackStatus;
  new_status: FeedbackStatus;
  admin_notes: string | null;
  admin_username: string;
  timestamp_utc: string;
}

export type CatalogueMode = "official" | "sandbox";
export type SyncStateLiteral = "ready" | "syncing" | "failed" | "uninitialized";

export interface CatalogueModeStatusResponse {
  active_mode: CatalogueMode;
  official_immutable: boolean;
  official_checksum_ok: boolean;
  official_product_count: number;
  sandbox_initialized: boolean;
  sandbox_product_count: number;
  sandbox_revision: number;
  sandbox_fingerprint: string;
  sync_status: SyncStateLiteral;
  last_sync_error: string | null;
}

export interface AdminSessionResponse {
  authenticated: boolean;
  configured: boolean;
  username: string | null;
  expires_at_utc: string | null;
  session_token?: string | null;
  sandbox_initialized: boolean;
  sandbox_revision: number;
  sync_status: SyncStateLiteral;
}

export interface SandboxSyncStatus {
  status: SyncStateLiteral;
  revision: number;
  content_fingerprint: string;
  product_count: number;
  fts5_current: boolean;
  faiss_current: boolean;
  fts5_product_count: number;
  faiss_vector_count: number;
  last_synced_at_utc: string | null;
  last_sync_duration_ms: number;
  steps_completed: string[];
  last_error: string | null;
}

export interface CategoryDistributionItem {
  category: string;
  total: number;
  in_stock: number;
  low_stock: number;
  out_of_stock: number;
}

export interface AdminAuditEntry {
  audit_id: number;
  action:
    | "CREATE"
    | "UPDATE"
    | "STOCK_UPDATE"
    | "BULK_STOCK_UPDATE"
    | "DELETE"
    | "RESTORE"
    | "INDEX_REBUILD"
    | "SANDBOX_RESET";
  product_id: string | null;
  previous_value: Record<string, unknown> | null;
  updated_value: Record<string, unknown> | null;
  timestamp_utc: string;
  admin_username: string;
  dataset_revision: number;
  content_fingerprint: string;
  sync_status: SyncStateLiteral;
  sync_error: string | null;
  can_restore: boolean;
  restored_from_audit_id: number | null;
}

export interface AdminDashboardStatsResponse {
  total_products: number;
  in_stock_count: number;
  low_stock_count: number;
  out_of_stock_count: number;
  archived_count: number;
  category_distribution: CategoryDistributionItem[];
  recently_modified: AdminAuditEntry[];
  recent_activity: AdminAuditEntry[];
  index_sync: SandboxSyncStatus;
  sandbox_revision: number;
  sandbox_fingerprint: string;
  official_checksum_ok: boolean;
  official_product_count: number;
  sandbox_conversations_count: number;
}

export interface AdminAttributeSchemaItem {
  key: string;
  value_types: string[];
  observed_unit: string | null;
  applicable_categories: string[];
  applicable_sub_categories: string[];
  sample_values: unknown[];
  populated_count: number;
}

export interface AdminSchemaResponse {
  categories: string[];
  sub_categories_by_category: Record<string, string[]>;
  brands: string[];
  stock_statuses: string[];
  attributes: AdminAttributeSchemaItem[];
}

export interface AdminProductCreatePayload {
  product_id?: string | null;
  title: string;
  brand: string;
  category: string;
  sub_category: string;
  description: string;
  attributes: Record<string, unknown>;
  price_inr: number;
  mrp_inr: number;
  stock_status: StockStatus;
  rating?: number | null;
  review_count?: number;
}

export interface AdminProductUpdatePayload {
  title: string;
  brand: string;
  category: string;
  sub_category: string;
  description: string;
  attributes: Record<string, unknown>;
  price_inr: number;
  mrp_inr: number;
  stock_status: StockStatus;
  rating?: number | null;
  review_count: number;
}

export interface AdminProductMutationResponse {
  product: ProductOut | null;
  deleted_product_id: string | null;
  updated_count: number;
  audit_entry: AdminAuditEntry;
  sync_status: SandboxSyncStatus;
}

export interface AdminAuditListResponse {
  total: number;
  limit: number;
  offset: number;
  items: AdminAuditEntry[];
}

export interface SandboxResetResponse {
  reset_completed: boolean;
  product_count: number;
  sandbox_revision: number;
  sandbox_fingerprint: string;
  cleared_conversations: boolean;
  sync_status: SandboxSyncStatus;
}
