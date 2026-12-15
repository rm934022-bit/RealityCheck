"""PolicyIntentParser supporting both general policy queries and product-dependent policy exceptions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from app.intelligence.contracts import PolicyTopicMatch, PreviousConversationState
from app.intelligence.policy_topic_registry import POLICY_GAP_PATTERNS, PolicyTopicRegistry
from app.retrieval.contracts import CategoryGateSignal, PolicyRetrievalResult, ResolvedEntity

_RETURN_GENERAL_CUE_RE = re.compile(r"\b(?:return|wapas|returnable)\b", re.IGNORECASE)
_BARE_WARRANTY_CTX_RE = re.compile(r"^\s*(?:any\s+)?warranty\s*(?:available|hai|hoga)?\s*\??$", re.IGNORECASE)
_POLICY_FALLBACK_CUE_RE = re.compile(
    r"(?:\?|\b(?:return|returns|send\s+back|deliver|delivery|shipping|ship|refund|warranty|guarantee|"
    r"cancel|cancellation|pay|payment|cod|cash|support|contact|helpline|fee|charges?|cost|worth|"
    r"seal|opened|damaged|defective|exchange|replace|coupon|promo|gst|tax|price\s+match|pre[\s\-]?order|back[\s\-]?order|low\s+stock)\b)",
    re.IGNORECASE,
)


@dataclass
class PolicyParseOutcome:
    """Matched policy topics, product-dependent upgrades, and uncovered policy-gap signals."""

    topics: list[PolicyTopicMatch] = field(default_factory=list)
    policy_gap_topics: list[str] = field(default_factory=list)


class PolicyIntentParser:
    """Maps English and Hinglish policy questions and product-category context to official policy topics."""

    def __init__(
        self,
        registry: PolicyTopicRegistry | None = None,
        policy_search_fn: Callable[[str], PolicyRetrievalResult] | None = None,
    ) -> None:
        self._reg = registry or PolicyTopicRegistry()
        self._policy_search_fn = policy_search_fn

    @property
    def registry(self) -> PolicyTopicRegistry:
        return self._reg

    def parse(
        self,
        *,
        normalized_query: str,
        resolved_entities: list[ResolvedEntity],
        category_gate: CategoryGateSignal,
        previous_state: PreviousConversationState | None = None,
    ) -> PolicyParseOutcome:
        if not normalized_query:
            return PolicyParseOutcome()

        gaps = [
            label for rx, label in POLICY_GAP_PATTERNS if rx.search(normalized_query)
        ]

        scored_matches: list[tuple[int, PolicyTopicMatch]] = []
        for entry in self._reg.topics:
            matched = False
            matched_span = ""
            for rx in entry.patterns:
                m = rx.search(normalized_query)
                if m is not None:
                    matched = True
                    matched_span = m.group(0).strip() or entry.topic_id
                    break
            if not matched:
                continue

            scored_matches.append(
                (
                    entry.priority,
                    PolicyTopicMatch(
                        topic_id=entry.topic_id,
                        section_ids=list(entry.section_ids),
                        topic_title=entry.title,
                        product_dependent=entry.product_dependent,
                        applicable_categories=list(entry.applicable_categories),
                        applicable_sub_categories=list(entry.applicable_sub_categories),
                        condition_notes=entry.condition_notes,
                        matched_span=matched_span,
                    ),
                )
            )

        # Product-dependent policy promotion (Section 17):
        # If the shopper asks a return question about a resolved product/category belonging to a hygiene-restricted
        # category (6.1 Beauty, 6.2 Earbuds/Earphones, 6.3 Trimmers) even without saying the generic word 'earbuds'
        # (for example by naming 'Glowveda GlideGo lip balm return hoga?' or 'Wavefin RippleLoop'), promote the
        # hygiene exception topic automatically!
        active_subs = set(category_gate.matched_sub_categories)
        active_cats = set(category_gate.matched_categories)
        already_ids = {m.topic_id for _, m in scored_matches}

        if _RETURN_GENERAL_CUE_RE.search(normalized_query):
            if active_subs & {"Wired Earphones", "Wireless Earbuds"}:
                if "hygiene_in_ear_audio_return" not in already_ids:
                    ent = self._reg.get("hygiene_in_ear_audio_return")
                    if ent:
                        scored_matches.append(
                            (
                                ent.priority,
                                PolicyTopicMatch(
                                    topic_id=ent.topic_id,
                                    section_ids=list(ent.section_ids),
                                    topic_title=ent.title,
                                    product_dependent=True,
                                    applicable_categories=list(ent.applicable_categories),
                                    applicable_sub_categories=list(ent.applicable_sub_categories),
                                    condition_notes=ent.condition_notes,
                                    matched_span="product_category_hygiene_context",
                                ),
                            )
                        )
            elif "Trimmers" in active_subs:
                if "hygiene_grooming_trimmer_return" not in already_ids:
                    ent = self._reg.get("hygiene_grooming_trimmer_return")
                    if ent:
                        scored_matches.append(
                            (
                                ent.priority,
                                PolicyTopicMatch(
                                    topic_id=ent.topic_id,
                                    section_ids=list(ent.section_ids),
                                    topic_title=ent.title,
                                    product_dependent=True,
                                    applicable_categories=list(ent.applicable_categories),
                                    applicable_sub_categories=list(ent.applicable_sub_categories),
                                    condition_notes=ent.condition_notes,
                                    matched_span="product_category_hygiene_context",
                                ),
                            )
                        )
            elif (
                (
                    active_subs
                    & {
                        "Face Wash",
                        "Shampoo",
                        "Hair Oil",
                        "Body Lotion",
                        "Sunscreen",
                        "Lip Balm",
                        "Deodorants & Perfumes",
                    }
                    or (
                        "Beauty & Personal Care" in active_cats
                        and not (active_subs & {"Hair Dryers", "Hair Straighteners", "Trimmers"})
                    )
                )
                and "hygiene_beauty_personal_care_return" not in already_ids
            ):
                ent = self._reg.get("hygiene_beauty_personal_care_return")
                if ent:
                    scored_matches.append(
                        (
                            ent.priority,
                            PolicyTopicMatch(
                                topic_id=ent.topic_id,
                                section_ids=list(ent.section_ids),
                                topic_title=ent.title,
                                product_dependent=True,
                                applicable_categories=list(ent.applicable_categories),
                                applicable_sub_categories=list(ent.applicable_sub_categories),
                                condition_notes=ent.condition_notes,
                                matched_span="product_category_hygiene_context",
                            ),
                        )
                    )

        # Contextual warranty follow-up ("Any warranty?", "warranty?" after browsing earbuds/backpacks) -> attribute lookup on active items
        has_active_prod_ctx = previous_state is not None and bool(
            previous_state.active_product_ids or previous_state.prior_sub_category or previous_state.prior_category
        )
        ctx_warranty_exempt = (
            has_active_prod_ctx
            and not resolved_entities
            and not category_gate.matched_sub_categories
            and bool(_BARE_WARRANTY_CTX_RE.search(normalized_query))
        )
        if ctx_warranty_exempt:
            scored_matches = [
                (p, m) for p, m in scored_matches if m.topic_id != "warranty_eligibility_and_duration"
            ]

        # Hybrid FTS5 + MiniLM Semantic policy routing fallback for paraphrased policy questions
        if (
            not scored_matches
            and not ctx_warranty_exempt
            and not gaps
            and not resolved_entities
            and category_gate.status == "insufficient_evidence"
            and self._policy_search_fn is not None
            and (len(normalized_query.split()) >= 2 or "?" in normalized_query)
            and _POLICY_FALLBACK_CUE_RE.search(normalized_query)
        ):
            pol_res = self._policy_search_fn(normalized_query)
            if pol_res.candidates:
                top_cand = pol_res.candidates[0]
                diag = top_cand.diagnostics
                strong_sem = diag.semantic_cosine is not None and diag.semantic_cosine >= 0.45
                strong_fts = diag.fts5_rank == 1 and diag.fts5_bm25 is not None and diag.fts5_bm25 <= -3.5
                strong_rule = "policy_topic_rule" in top_cand.match_methods
                if strong_sem or strong_fts or strong_rule:
                    top_sid = top_cand.section_id
                    matched_entry = next(
                        (e for e in self._reg.topics if e.section_ids and e.section_ids[0] == top_sid),
                        next((e for e in self._reg.topics if top_sid in e.section_ids), None),
                    )
                    if matched_entry is not None:
                        scored_matches.append(
                            (
                                matched_entry.priority,
                                PolicyTopicMatch(
                                    topic_id=matched_entry.topic_id,
                                    section_ids=list(matched_entry.section_ids),
                                    topic_title=matched_entry.title,
                                    product_dependent=matched_entry.product_dependent,
                                    applicable_categories=list(matched_entry.applicable_categories),
                                    applicable_sub_categories=list(matched_entry.applicable_sub_categories),
                                    condition_notes=matched_entry.condition_notes,
                                    matched_span="semantic_fts5_policy_fusion",
                                ),
                            )
                        )

        scored_matches.sort(key=lambda x: (-x[0], x[1].topic_id))
        ordered_topics = [m for _, m in scored_matches]

        # Prune generic 'return_window' / 'return_eligibility' or 'cancellation_general' when a more specific sibling rule already matched
        specific_ids = {t.topic_id for t in ordered_topics}
        if specific_ids & {
            "hygiene_in_ear_audio_return",
            "hygiene_beauty_personal_care_return",
            "hygiene_grooming_trimmer_return",
            "free_returns_no_restocking_fee",
            "returned_item_condition",
            "how_to_start_return",
            "sale_and_discounted_item_policy",
        }:
            ordered_topics = [
                t for t in ordered_topics if t.topic_id not in ("return_window", "return_eligibility")
            ]
        elif "return_window" in specific_ids and "return_eligibility" in specific_ids:
            ordered_topics = [t for t in ordered_topics if t.topic_id != "return_eligibility"]
        if specific_ids & {"cancellation_before_dispatch", "cancellation_after_dispatch"}:
            ordered_topics = [t for t in ordered_topics if t.topic_id != "cancellation_general"]

        _ = resolved_entities
        return PolicyParseOutcome(topics=ordered_topics, policy_gap_topics=gaps)
