# RealityCheck REST API Reference

Base URL (local dev): `http://127.0.0.1:8000/api`

## Endpoints

### `GET /api/health`
Returns service readiness, active dataset label (`SYNTHETIC_DEV_DATASET` vs official), `is_synthetic`, `policy_label`, product and policy counts, active embedding model, and active LLM adapter.

### `GET /api/products`
Query parameters:
- `q` (string): Full-text substring filter across title, description, brand, category, color, material, and SKU ID.
- `category`, `color`, `material`, `brand`, `size`: Exact/attribute filters.
- `min_price`, `max_price` (float): INR price bounds.
- `in_stock` (boolean): Filter availability.
- `min_rating` (float): Minimum verified rating (`0`–`5`).
- `sort`: `featured` | `price_asc` | `price_desc` | `rating_desc` | `title_asc`.
- `page`, `page_size`: Pagination controls.

Returns `total`, `items`, and live `facets` (`categories`, `colors`, `materials`, `brands`, `min_price_inr`, `max_price_inr`).

### `GET /api/products/{product_id}`
Returns the verified product record and all applicable retail policy sections (`applicable_policies`). Returns `404` when the SKU does not exist.

### `GET /api/policies`
Returns all ingested retail policy sections along with `policy_label` and `is_demonstration`.

### `POST /api/chat`
Request body (`ChatRequest`):
```json
{
  "message": "Only black ones.",
  "conversation_id": "optional-uuid",
  "reset_constraints": false,
  "remove_constraint_key": null
}
```
Response (`ChatResponse`):
- `conversation_id`, `message_id`
- `response_type`: `"verified_answer"` | `"clarification"` | `"refusal"`
- `answer_text`: Verified or safe fallback text
- `active_constraints`: Current merged `ConstraintState`
- `products`: DB-rendered `EvidenceProductItem[]` (`verified_price_inr`, `stock_qty`, `in_stock`, `verified_attributes`, `dataset_source`)
- `policies`: Cited `EvidencePolicyItem[]` (`section_id`, `title`, `excerpt`, `source_file`)
- `clarification_options`: Suggested exact SKUs when `response_type === "clarification"`
- `verification`: `VerificationAudit` (`passed`, `checks_run`, `rejected_claims`, `corrections_applied`, `fact_sources`)
- `telemetry`: `TelemetryMetrics` (`latency_ms`, `retrieval_ms`, `generation_ms`, `verification_ms`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, `model_name`)

### `GET /api/conversations` & `GET /api/conversations/{conversation_id}` & `DELETE /api/conversations/{conversation_id}`
Manage persistent conversation threads and stored constraints.

### `GET /api/evaluation/cases` | `GET /api/evaluation/latest` | `POST /api/evaluation/run`
Inspect evaluation test cases, retrieve the latest stored run (`"Not evaluated"` when none exists), or execute the test suite end-to-end against the active pipeline.
