from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.db.database import get_connection, utc_now_iso
from backend.app.db.schemas import (
    ChatRequest,
    ChatResponse,
    ConstraintState,
    TelemetryMetrics,
)
from backend.app.llm.adapters import BaseModelAdapter, get_model_adapter
from backend.app.nlu.parser import parse_customer_query
from backend.app.retrieval.hybrid import HybridRetriever
from backend.app.verification.verifier import RealityCheckVerifier


class ShoppingAssistantPipeline:
    """End-to-end orchestrator: NLU -> Hybrid Retrieval -> Grounded LLM -> Verification."""

    def __init__(
        self,
        retriever: Optional[HybridRetriever] = None,
        verifier: Optional[RealityCheckVerifier] = None,
        db_path: Optional[Path] = None,
    ) -> None:
        self.db_path = db_path
        self.retriever = retriever or HybridRetriever(db_path=db_path)
        self.verifier = verifier or RealityCheckVerifier(db_path=db_path or self.retriever.db_path)
        self._ephemeral_constraints: Dict[str, ConstraintState] = {}

    def _get_dataset_notice(self) -> str:
        with get_connection(self.retriever.db_path) as conn:
            rows = conn.execute("SELECT key, value FROM dataset_metadata").fetchall()
        meta = {r["key"]: r["value"] for r in rows}
        source = meta.get("dataset_source", "SYNTHETIC_DEV_DATASET")
        is_syn = meta.get("is_synthetic", "true") == "true"
        pol = meta.get("policy_label", "DEMONSTRATION_POLICY")
        if is_syn:
            return f"Catalogue: {source} (synthetic dev data) · Policies: {pol}"
        return f"Catalogue: {source} · Policies: {pol}"

    def _load_or_create_conversation(
        self,
        conversation_id: Optional[str],
        first_message: str,
        persist: bool = True,
    ) -> tuple[str, ConstraintState]:
        if not persist:
            cid = conversation_id or f"ephemeral-{uuid.uuid4()}"
            prior = self._ephemeral_constraints.get(cid, ConstraintState())
            return cid, prior.model_copy(deep=True)

        now = utc_now_iso()
        with get_connection(self.retriever.db_path) as conn:
            if conversation_id:
                row = conn.execute(
                    "SELECT id, constraints_json FROM conversations WHERE id = ?",
                    (conversation_id,),
                ).fetchone()
                if row:
                    data = json.loads(row["constraints_json"] or "{}")
                    return row["id"], ConstraintState(**data)

            cid = conversation_id or str(uuid.uuid4())
            title = first_message.strip()[:56] or "New Shopping Session"
            conn.execute(
                """
                INSERT INTO conversations (id, title, constraints_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (cid, title, "{}", now, now),
            )
            return cid, ConstraintState()

    def _save_turn(
        self,
        conversation_id: str,
        user_msg: str,
        response: ChatResponse,
    ) -> None:
        now = utc_now_iso()
        with get_connection(self.retriever.db_path) as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, role, content, response_type, payload_json,
                    latency_ms, input_tokens, output_tokens, estimated_cost_usd, created_at
                ) VALUES (?, ?, 'user', ?, NULL, NULL, NULL, NULL, NULL, NULL, ?)
                """,
                (str(uuid.uuid4()), conversation_id, user_msg, now),
            )
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, role, content, response_type, payload_json,
                    latency_ms, input_tokens, output_tokens, estimated_cost_usd, created_at
                ) VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    response.message_id,
                    conversation_id,
                    response.answer_text,
                    response.response_type,
                    response.model_dump_json(),
                    response.telemetry.latency_ms,
                    response.telemetry.input_tokens,
                    response.telemetry.output_tokens,
                    response.telemetry.estimated_cost_usd,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE conversations
                SET constraints_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (response.active_constraints.model_dump_json(), now, conversation_id),
            )

    def handle_chat(
        self,
        request: ChatRequest,
        model_adapter: Optional[BaseModelAdapter] = None,
        persist: bool = True,
    ) -> ChatResponse:
        total_t0 = time.perf_counter()
        conv_id, prior_constraints = self._load_or_create_conversation(
            request.conversation_id,
            request.message,
            persist=persist,
        )

        if request.reset_constraints:
            prior_constraints = ConstraintState()
        elif request.remove_constraint_key:
            key = request.remove_constraint_key
            if hasattr(prior_constraints, key):
                default_val = [] if key == "keywords" else None
                setattr(prior_constraints, key, default_val)

        brands = self.retriever.get_known_brands()
        parsed = parse_customer_query(
            request.message,
            prior_constraints=prior_constraints,
            known_brands=brands,
        )

        ret_t0 = time.perf_counter()
        retrieval = self.retriever.search_products(parsed, limit=8)
        retrieval_ms = round((time.perf_counter() - ret_t0) * 1000.0, 3)

        adapter = model_adapter or get_model_adapter(request.adapter_override)
        gen_result = adapter.generate(parsed, retrieval)

        verified = self.verifier.verify(parsed, retrieval, gen_result.output)
        total_ms = round((time.perf_counter() - total_t0) * 1000.0, 3)

        telemetry = TelemetryMetrics(
            latency_ms=total_ms,
            retrieval_ms=retrieval_ms,
            generation_ms=gen_result.latency_ms,
            verification_ms=verified.verification_ms,
            input_tokens=gen_result.input_tokens,
            output_tokens=gen_result.output_tokens,
            estimated_cost_usd=gen_result.estimated_cost_usd,
            model_name=gen_result.model_name,
        )

        response = ChatResponse(
            conversation_id=conv_id,
            message_id=str(uuid.uuid4()),
            response_type=verified.response_type,  # type: ignore[arg-type]
            answer_text=verified.answer_text,
            active_constraints=parsed.merged_constraints,
            products=verified.products,
            policies=verified.policies,
            clarification_options=verified.clarification_options,
            verification=verified.audit,
            telemetry=telemetry,
            dataset_notice=self._get_dataset_notice(),
        )

        if persist:
            self._save_turn(conv_id, request.message, response)
        else:
            self._ephemeral_constraints[conv_id] = response.active_constraints.model_copy(deep=True)

        return response
