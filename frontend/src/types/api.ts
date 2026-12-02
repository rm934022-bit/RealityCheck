export interface ProductRecord {
  id: string;
  title: string;
  description: string;
  category: string;
  subcategory: string | null;
  brand: string;
  price_inr: number;
  currency: string;
  stock_qty: number;
  in_stock: boolean;
  rating: number | null;
  rating_count: number;
  color: string | null;
  material: string | null;
  size_options: string[];
  attributes: Record<string, string | number | boolean>;
  image_url: string | null;
  dataset_source: string;
  is_synthetic: boolean;
}

export interface PolicySection {
  section_id: string;
  policy_name: string;
  title: string;
  content: string;
  applies_to: string[];
  source_file: string;
  is_demonstration: boolean;
}

export interface ConstraintState {
  category: string | null;
  subcategory: string | null;
  max_price_inr: number | null;
  min_price_inr: number | null;
  color: string | null;
  material: string | null;
  brand: string | null;
  size: string | null;
  in_stock_only: boolean | null;
  min_rating: number | null;
  keywords: string[];
}

export interface EvidenceProductItem {
  product_id: string;
  title: string;
  brand: string;
  category: string;
  verified_price_inr: number;
  currency: string;
  stock_qty: number;
  in_stock: boolean;
  rating: number | null;
  rating_count: number;
  color: string | null;
  material: string | null;
  size_options: string[];
  verified_attributes: Record<string, string | number | boolean>;
  image_url: string | null;
  dataset_source: string;
  is_synthetic: boolean;
  matched_fields: string[];
}

export interface EvidencePolicyItem {
  section_id: string;
  policy_name: string;
  title: string;
  excerpt: string;
  source_file: string;
  is_demonstration: boolean;
}

export interface VerificationAudit {
  passed: boolean;
  checks_run: string[];
  rejected_claims: string[];
  corrections_applied: string[];
  fact_sources: string[];
}

export interface TelemetryMetrics {
  latency_ms: number;
  retrieval_ms: number;
  generation_ms: number;
  verification_ms: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number | null;
  model_name: string;
}

export type ResponseType = "verified_answer" | "clarification" | "refusal";

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  response_type: ResponseType;
  answer_text: string;
  active_constraints: ConstraintState;
  products: EvidenceProductItem[];
  policies: EvidencePolicyItem[];
  clarification_options: string[];
  verification: VerificationAudit;
  telemetry: TelemetryMetrics;
  dataset_notice: string;
}

export interface HealthResponse {
  status: string;
  project: string;
  competition: string;
  problem_id: string;
  dataset_source: string;
  is_synthetic: boolean;
  policy_label: string;
  is_demonstration_policy: boolean;
  product_count: number;
  policy_section_count: number;
  embedding_model: string;
  llm_adapter: string;
}

export interface CatalogueFacets {
  categories: { name: string; count: number }[];
  colors: string[];
  materials: string[];
  brands: string[];
  min_price_inr: number;
  max_price_inr: number;
}

export interface ProductsListResponse {
  total: number;
  page: number;
  page_size: number;
  items: ProductRecord[];
  facets: CatalogueFacets;
}

export interface ProductDetailResponse {
  product: ProductRecord;
  applicable_policies: PolicySection[];
}

export interface ConversationSummary {
  id: string;
  title: string;
  constraints: ConstraintState;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  response_type: ResponseType | null;
  payload: ChatResponse | null;
  created_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  constraints: ConstraintState;
  messages: ConversationMessage[];
}

export interface EvaluationMetrics {
  total_cases: number;
  cases_passed: number;
  groundedness: number | null;
  answer_helpfulness: number | null;
  refusal_accuracy: number | null;
  clarification_accuracy: number | null;
  price_verification: number | null;
  citation_coverage: number | null;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  total_input_tokens: number;
  total_output_tokens: number;
  estimated_cost_usd: number | null;
}

export interface EvaluationCaseResult {
  id: string;
  category: string;
  turns: string[];
  description: string;
  expected_response_type: ResponseType;
  actual_response_type: ResponseType;
  expected_product_ids: string[];
  actual_product_ids: string[];
  cited_policies: string[];
  verification_passed: boolean;
  actual_answer_preview: string;
  passed: boolean;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
}

export interface EvaluationRunResponse {
  has_run: boolean;
  status?: string;
  message?: string;
  run_id?: string;
  suite_label?: string;
  is_official?: boolean;
  notice?: string;
  model_name?: string;
  started_at?: string;
  completed_at?: string;
  metrics?: EvaluationMetrics;
  results?: EvaluationCaseResult[];
}
