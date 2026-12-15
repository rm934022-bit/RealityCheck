"""Hybrid PolicyRetrievalEngine across the 30 official Saffron Retail policy subsections."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.repositories.policy_repository import PolicyRepository, normalize_section_identifier
from app.retrieval.contracts import (
    CandidateSignalBreakdown,
    PolicyCandidate,
    PolicyRetrievalQuery,
    PolicyRetrievalResult,
    RetrievalDiagnostics,
)
from app.retrieval.diagnostics import StageTimer
from app.retrieval.lexical_search import LexicalSearchEngine
from app.retrieval.normalizer import QueryNormalizer
from app.retrieval.semantic_search import SemanticSearchEngine
from app.schemas.policy import PolicySection

_EXPLICIT_SECTION_RE = re.compile(
    r"(?:§|\bsection\s+|\bsec\.?\s+)(\d+(?:\.\d+)?)\b|\b([1-8]\.[1-7])\b",
    re.IGNORECASE,
)

# Indexing aliases injected into policies_fts so bilingual queries match exact subsection concepts
POLICY_TOPIC_INDEX_ALIASES: dict[str, str] = {
    "1.1": "return window 30 days delivery kitne din wapas return period deadline",
    "1.2": "free returns no restocking fee doorstep pickup return charge cost",
    "1.3": "condition returned items unused unwashed original tags shoebox packaging",
    "1.4": "how to start initiate return my orders pickup scheduled 2 business days",
    "1.5": "refund timeline method 5 7 business days cod bank account upi store credit",
    "1.6": "exchange size chota bada colour apparel footwear kurta kurti shirt shoes",
    "1.7": "damaged defective wrong item broken kharab tuta replacement photo",
    "2.1": "free delivery shipping charges 499 49 order minimum threshold",
    "2.2": "delivery timelines metro 2 4 days 4 7 business days kitne din me aayega",
    "2.3": "where we deliver india serviceable pin code international shipping outside india",
    "2.4": "order tracking link sms email dispatched",
    "2.5": "stock status out of stock low stock preorder backorder cannot be ordered",
    "3.1": "which products carry brand warranty warranty_months no warranty period",
    "3.2": "what warranty covers manufacturing defects household repair replace",
    "3.3": "what warranty does not cover physical liquid water damage misuse consumables battery filter gasket",
    "3.4": "how to make warranty claim kharab ho gaya invoice customer support service partner",
    "4.1": "accepted payment methods upi credit card debit card net banking mobile wallet cod",
    "4.2": "cash on delivery cod limit 10000 10,000 extra fee pay cash upi",
    "4.3": "failed payment money debited order not placed reversed 5 7 days",
    "5.1": "cancel order before dispatch my orders free cancellation",
    "5.2": "cancel after dispatch shipped ship ho gaya refuse delivery cannot cancel",
    "6.1": "non returnable hygiene beauty personal care face wash shampoo hair oil body lotion sunscreen lip balm deodorant perfume seal opened khol",
    "6.2": "non returnable in ear audio wired earphones wireless earbuds hygiene seal broken opened khol",
    "6.3": "non returnable personal grooming beard trimmer used",
    "7.1": "selling price mrp inclusive of gst tax alag se discount difference",
    "7.2": "price changes snapshot 1 october 2026 moment place order",
    "7.3": "coupons promo code one coupon per order combine delivery charges",
    "7.4": "no price match matching amazon flipkart other website store sasta",
    "7.5": "sale discounted items return policy warranty same as full price",
    "8.1": "customer support contact email phone number call hours 9 am 9 pm ist",
}


@dataclass(frozen=True)
class _TopicRule:
    topic_name: str
    section_ids: tuple[str, ...]
    pattern: re.Pattern[str]
    priority_weight: float = 1.0


# Fine-grained topic & exception distinction rules (Section 20)
_TOPIC_RULES: tuple[_TopicRule, ...] = (
    # Hygiene / Non-returnable category-specific exceptions MUST take precedence over generic 'return' (1.1)
    _TopicRule(
        "hygiene_in_ear_audio_return",
        ("6.2",),
        re.compile(r"(?=.*\b(?:earbuds?|earphones?|in[\s\-]?ear)\b)(?=.*\b(?:return|wapas|seal|khol|opened|broken)\b)"),
        priority_weight=1.6,
    ),
    _TopicRule(
        "hygiene_beauty_seal_return",
        ("6.1",),
        re.compile(
            r"(?=.*\b(?:face\s+wash|shampoo|hair\s+oil|body\s+lotion|sunscreen|lip\s+balm|deodorant|perfume|beauty|cosmetic)\b)"
            r"(?=.*\b(?:return|wapas|seal|khol|opened|used)\b)"
        ),
        priority_weight=1.6,
    ),
    _TopicRule(
        "hygiene_grooming_trimmer_return",
        ("6.3",),
        re.compile(r"(?=.*\b(?:trimmers?)\b)(?=.*\b(?:return|wapas|used|use\s+kar|seal)\b)"),
        priority_weight=1.6,
    ),
    # Cancellation before dispatch vs after dispatch
    _TopicRule(
        "cancellation_before_dispatch_explicit",
        ("5.1",),
        re.compile(
            r"(?=.*\b(?:cancel|cancellation)\b)"
            r"(?=.*\b(?:before\s+dispatch|before\s+shipping|not\s+shipped|not\s+dispatched|dispatch\s+se\s+pehle|ship\s+se\s+pehle)\b)"
        ),
        priority_weight=1.65,
    ),
    _TopicRule(
        "cancellation_after_dispatch",
        ("5.2",),
        re.compile(
            r"(?=.*\b(?:cancel|cancellation)\b)"
            r"(?!.*\bbefore\s+(?:dispatch|shipping)\b)"
            r"(?=.*\b(?:after\s+dispatch|after\s+shipping|already\s+(?:shipped|dispatched)|shipped|dispatched|ship\s+ho\s+gaya|nikal\s+gaya)\b)"
        ),
        priority_weight=1.6,
    ),
    _TopicRule(
        "cancellation_general",
        ("5.1", "5.2"),
        re.compile(r"\b(?:cancel|cancellation)\b"),
        priority_weight=1.0,
    ),
    # Warranty claims vs exclusions vs coverage vs availability
    _TopicRule(
        "warranty_claim_process",
        ("3.4",),
        re.compile(
            r"(?=.*\bwarranty\b)(?=.*\b(?:claim|kaise|how|kharab|repair|service|broken|defect|defective|stopped\s+working)\b)"
        ),
        priority_weight=1.65,
    ),
    _TopicRule(
        "warranty_exclusions",
        ("3.3",),
        re.compile(
            r"(?=.*\bwarranty\b)(?=.*\b(?:water\s+damage|liquid|spills?|accidental(?:\s+damage)?|physical\s+damage|dropped|tuta|crack(?:ed)?|battery|consumable|cover\s+not|not\s+cover)\b)"
        ),
        priority_weight=1.35,
    ),
    _TopicRule(
        "warranty_coverage",
        ("3.2", "3.1"),
        re.compile(r"(?=.*\bwarranty\b)(?=.*\b(?:cover|covers|manufacturing)\b)"),
        priority_weight=1.15,
    ),
    _TopicRule(
        "warranty_availability",
        ("3.1",),
        re.compile(r"\bwarranty\b"),
        priority_weight=0.95,
    ),
    # Damaged / defective / wrong item (exclude 'seal broken' which refers to hygiene seal 6.1/6.2)
    _TopicRule(
        "damaged_or_wrong_item",
        ("1.7",),
        re.compile(r"(?:\b(?:damaged|defective|wrong\s+item|tuta|galat\s+item|missing\s+part)\b|(?<!seal )(?<!seal is )\bbroken\b)"),
        priority_weight=1.25,
    ),
    # Exchanges (size / colour)
    _TopicRule(
        "size_colour_exchange",
        ("1.6",),
        re.compile(r"\b(?:exchange|replace\s+size|size\s+chota|size\s+bada|different\s+size|different\s+colour)\b"),
        priority_weight=1.35,
    ),
    # Free returns / restocking fee / pickup
    _TopicRule(
        "free_return_restocking_fee",
        ("1.2",),
        re.compile(r"\b(?:restocking|return\s+charge|return\s+fee|pickup\s+charge|free\s+return)\b"),
        priority_weight=1.35,
    ),
    # Return condition (tags, shoebox, unwashed)
    _TopicRule(
        "return_item_condition",
        ("1.3",),
        re.compile(r"(?=.*\breturn\b)(?=.*\b(?:tag|tags|washed|shoebox|box|packaging|worn)\b)"),
        priority_weight=1.3,
    ),
    # Refund timeline & COD refund
    _TopicRule(
        "refund_processing",
        ("1.5",),
        re.compile(r"\b(?:refund|paisa\s+wapas|money\s+back|store\s+credit)\b"),
        priority_weight=1.25,
    ),
    # Sale / discounted item return or warranty
    _TopicRule(
        "sale_discounted_item_policy",
        ("7.5", "1.1"),
        re.compile(r"(?=.*\b(?:sale|discount|discounted)\b)(?=.*\b(?:return|warranty|exchange)\b)"),
        priority_weight=1.35,
    ),
    # General return window / process
    _TopicRule(
        "return_window",
        ("1.1", "1.4"),
        re.compile(r"\b(?:return|returns|wapas)\b"),
        priority_weight=0.95,
    ),
    # Free delivery & shipping charges vs timelines vs international shipping
    _TopicRule(
        "international_or_pincode_delivery",
        ("2.3",),
        re.compile(r"\b(?:international|outside\s+india|across\s+india|abroad|usa|dubai|uk|pin\s*code|serviceable)\b"),
        priority_weight=1.4,
    ),
    _TopicRule(
        "free_delivery_charges",
        ("2.1",),
        re.compile(
            r"(?:\b(?:free\s+delivery|free\s+shipping|(?:shipping|delivery)\s+(?:is\s+)?free|delivery\s+charge|delivery\s+fee|shipping\s+charge|shipping\s+fee|shipping\s+cost)\b"
            r"|(?=.*\b(?:shipping|delivery)\b)(?=.*\b(?:free|499|order\s+worth|charges?|fees?)\b))"
        ),
        priority_weight=1.4,
    ),
    _TopicRule(
        "order_tracking",
        ("2.4",),
        re.compile(r"\b(?:track|tracking)\b"),
        priority_weight=1.25,
    ),
    _TopicRule(
        "delivery_timelines",
        ("2.2",),
        re.compile(r"\b(?:delivery\s+time|how\s+many\s+days\s+to\s+deliver|kitne\s+din\s+me\s+deliver|metro\s+delivery|shipping\s+time)\b"),
        priority_weight=1.3,
    ),
    # Out-of-stock / pre-order
    _TopicRule(
        "preorder_backorder_stock_policy",
        ("2.5",),
        re.compile(r"\b(?:pre[\s\-]?order|back[\s\-]?order|restock)\b"),
        priority_weight=1.3,
    ),
    # Payments, COD & failed debits
    _TopicRule(
        "failed_payment_debit",
        ("4.3",),
        re.compile(r"\b(?:debited|kat\s+gaya|payment\s+failed|failed\s+payment)\b"),
        priority_weight=1.4,
    ),
    _TopicRule(
        "cash_on_delivery",
        ("4.2",),
        re.compile(r"\b(?:cod|cash\s+on\s+delivery)\b"),
        priority_weight=1.35,
    ),
    _TopicRule(
        "accepted_payment_methods",
        ("4.1",),
        re.compile(r"\b(?:payment\s+methods?|upi|net\s+banking|debit\s+card|credit\s+card|wallets?)\b"),
        priority_weight=1.05,
    ),
    # Prices, GST, Coupons & Price Match
    _TopicRule(
        "price_matching",
        ("7.4",),
        re.compile(r"\b(?:price\s+match|match\s+price|amazon|flipkart|other\s+website)\b"),
        priority_weight=1.45,
    ),
    _TopicRule(
        "coupons_and_promo_codes",
        ("7.3",),
        re.compile(r"\b(?:coupons?|promo\s+codes?|voucher)\b"),
        priority_weight=1.35,
    ),
    _TopicRule(
        "gst_and_selling_price",
        ("7.1",),
        re.compile(r"\b(?:gst|tax|inclusive\s+of\s+tax)\b"),
        priority_weight=1.4,
    ),
    # Customer Support
    _TopicRule(
        "customer_support_contact",
        ("8.1",),
        re.compile(r"\b(?:customer\s+care|customer\s+support|helpline|contact\s+number|support\s+email|phone\s+number)\b"),
        priority_weight=1.35,
    ),
)

# General policy gap topics NOT covered in policy.md (emitted as diagnostic signals, not final refusals)
_POLICY_GAP_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:loyalty\s+points?|reward\s+points?|saffron\s+coins?|coins?|membership|vip\s+tier)\b"), "loyalty_or_rewards_program"),
    (re.compile(r"\b(?:emi|no[\s\-]?cost\s+emi|installments?|instalments?|bnpl|pay\s+later)\b"), "emi_or_installment_financing"),
    (re.compile(r"\b(?:gift\s+wrap(?:ping)?|gift\s+cards?|gift\s+message)\b"), "gift_wrapping_or_gift_cards"),
    (re.compile(r"\b(?:wholesale|bulk\s+discount|corporate\s+order|gst\s+input\s+invoice|b2b)\b"), "b2b_or_bulk_orders"),
    (re.compile(r"\b(?:alteration|tailoring|stitching\s+service)\b"), "alteration_service"),
)


class PolicyRetrievalEngine:
    """Retrieves exact policy subsections using topic routing, FTS5 BM25, FAISS, and cross-references."""

    def __init__(
        self,
        *,
        db_path: Path,
        indexes_dir: Path,
        models_dir: Path,
        embedding_model_name: str = "all-MiniLM-L6-v2",
    ) -> None:
        self._db_path = db_path.resolve()
        self._policy_repo = PolicyRepository(self._db_path)
        self._normalizer = QueryNormalizer()
        self._lexical_engine = LexicalSearchEngine(self._db_path, indexes_dir)
        self._semantic_engine = SemanticSearchEngine(
            db_path=self._db_path,
            indexes_dir=indexes_dir,
            models_dir=models_dir,
            model_name=embedding_model_name,
        )
        all_secs = self._policy_repo.list_sections()
        self._sections_by_id: dict[str, PolicySection] = {s.section_id: s for s in all_secs}

    def retrieve(self, request: PolicyRetrievalQuery) -> PolicyRetrievalResult:
        timer = StageTimer()
        warnings: list[str] = []

        norm = self._normalizer.normalize(request.query)
        norm_ms = timer.mark("normalization")

        if not norm.normalized_query:
            total = timer.total_ms()
            return PolicyRetrievalResult(
                original_query=request.query,
                normalized_query="",
                detected_topics=[],
                product_category_context=request.product_category_hint,
                policy_gap_signals=[],
                candidates=[],
                retrieval_mode=request.mode,
                latency_ms=total,
                diagnostics=RetrievalDiagnostics(
                    normalization_ms=norm_ms,
                    total_latency_ms=total,
                    fts5_available=self._lexical_engine.fts5_available,
                    semantic_available=self._semantic_engine.ensure_loaded(),
                ),
            )

        qtext = norm.normalized_query
        if request.product_category_hint:
            qtext_with_ctx = f"{qtext} {request.product_category_hint.lower()}"
        else:
            qtext_with_ctx = qtext

        # 1. Detect policy gap signals
        gap_signals = [label for rx, label in _POLICY_GAP_PATTERNS if rx.search(qtext_with_ctx)]

        # 2. Exact section ID mentions (e.g. 'section 3.1', '6.2')
        explicit_sec_ids: list[str] = []
        for m in _EXPLICIT_SECTION_RE.finditer(request.query):
            raw_sid = m.group(1) or m.group(2)
            norm_sid = normalize_section_identifier(raw_sid)
            if norm_sid in self._sections_by_id:
                sec_obj = self._sections_by_id[norm_sid]
                if sec_obj.is_parent and not request.include_parent_sections:
                    for child in self._policy_repo.get_subsections_for_parent(norm_sid):
                        if child.section_id not in explicit_sec_ids:
                            explicit_sec_ids.append(child.section_id)
                elif norm_sid not in explicit_sec_ids:
                    explicit_sec_ids.append(norm_sid)

        # 3. Topic & product-category rule evaluation
        topic_scores: dict[str, float] = {}
        section_topics: dict[str, list[str]] = {}
        detected_topics: list[str] = []

        if request.mode in ("hybrid", "hybrid_constrained"):
            for rule in _TOPIC_RULES:
                if rule.pattern.search(qtext_with_ctx):
                    detected_topics.append(rule.topic_name)
                    for rank_pos, sid in enumerate(rule.section_ids, start=1):
                        if sid not in self._sections_by_id:
                            continue
                        contrib = rule.priority_weight / (10.0 + rank_pos)
                        topic_scores[sid] = topic_scores.get(sid, 0.0) + contrib
                        section_topics.setdefault(sid, []).append(rule.topic_name)

        ent_ms = timer.mark("topic_routing")

        # 4. FTS5 BM25 search over policies_fts
        fts_hits = []
        if request.mode in ("lexical_fts5", "hybrid", "hybrid_constrained"):
            self._lexical_engine.ensure_built(policy_topic_aliases=POLICY_TOPIC_INDEX_ALIASES)
            extra_toks = request.product_category_hint.lower().split() if request.product_category_hint else None
            fts_hits = self._lexical_engine.search_policies(
                norm,
                limit=15,
                include_parent_sections=request.include_parent_sections,
                extra_tokens=extra_toks,
            )
        lex_ms = timer.mark("lexical")

        # 5. Semantic FAISS search over 30 policy subsections
        sem_hits = []
        q_emb_ms = 0.0
        sem_ms = 0.0
        if request.mode in ("semantic_faiss", "hybrid", "hybrid_constrained"):
            sem_out = self._semantic_engine.search_policies(qtext_with_ctx, limit=15)
            q_emb_ms = sem_out.query_embedding_ms
            sem_ms = sem_out.vector_search_ms
            if sem_out.warning:
                warnings.append(sem_out.warning)
            sem_hits = sem_out.hits

        # 6. Weighted Reciprocal Rank Fusion over Policy Subsections
        rrf_k = 30
        rrf_scores: dict[str, float] = {}
        methods_map: dict[str, list[str]] = {}
        breakdowns: dict[str, CandidateSignalBreakdown] = {}

        def _bd(sid: str) -> CandidateSignalBreakdown:
            if sid not in breakdowns:
                breakdowns[sid] = CandidateSignalBreakdown()
            return breakdowns[sid]

        for r_idx, sid in enumerate(explicit_sec_ids, start=1):
            rrf_scores[sid] = rrf_scores.get(sid, 0.0) + 12.0 / (rrf_k + r_idx)
            _bd(sid).exact_id_rank = r_idx
            methods_map.setdefault(sid, []).append("exact_section_id")

        if request.mode != "exact_only" or not explicit_sec_ids:
            sorted_topics = sorted(topic_scores.items(), key=lambda kv: (-kv[1], kv[0]))
            for r_idx, (sid, t_val) in enumerate(sorted_topics, start=1):
                # Scale topic contribution by rule priority so specific hygiene/post-dispatch rules beat generic 'return'
                rrf_scores[sid] = rrf_scores.get(sid, 0.0) + (3.6 * t_val * 10.0) / (rrf_k + r_idx)
                _bd(sid).entity_rank = r_idx
                methods_map.setdefault(sid, []).append("policy_topic_rule")

        for r_idx, l_hit in enumerate(fts_hits, start=1):
            sid = l_hit.item_id
            rrf_scores[sid] = rrf_scores.get(sid, 0.0) + 2.2 / (rrf_k + r_idx)
            bd = _bd(sid)
            bd.fts5_rank = r_idx
            bd.fts5_bm25 = l_hit.bm25_score
            methods_map.setdefault(sid, []).append("fts5_bm25")

        for r_idx, s_hit in enumerate(sem_hits, start=1):
            sid = s_hit.item_id
            # Guard weak semantic-only drift when policy_gap_signals triggered and no lexical/topic hit exists
            if gap_signals and sid not in topic_scores and sid not in {h.item_id for h in fts_hits} and s_hit.cosine_score < 0.42:
                continue
            rrf_scores[sid] = rrf_scores.get(sid, 0.0) + 1.8 / (rrf_k + r_idx)
            bd = _bd(sid)
            bd.semantic_rank = r_idx
            bd.semantic_cosine = s_hit.cosine_score
            methods_map.setdefault(sid, []).append("semantic_faiss")

        ranked_sids = sorted(rrf_scores.keys(), key=lambda s: (-rrf_scores[s], s))
        if not request.include_parent_sections:
            ranked_sids = [s for s in ranked_sids if not self._sections_by_id[s].is_parent]

        candidates: list[PolicyCandidate] = []
        for rank_idx, sid in enumerate(ranked_sids[: request.limit], start=1):
            sec = self._sections_by_id[sid]
            bd = _bd(sid)
            bd.rrf_score = round(rrf_scores[sid], 8)

            # Resolve cross-referenced sections (e.g. '1.7', '1', '8') directly from PolicyRepository
            cross_refs: list[PolicySection] = []
            for ref_id in sec.referenced_sections:
                ref_sec = self._sections_by_id.get(ref_id)
                if ref_sec is not None:
                    cross_refs.append(ref_sec)

            candidates.append(
                PolicyCandidate(
                    section_id=sid,
                    section=sec,
                    rank=rank_idx,
                    match_methods=list(dict.fromkeys(methods_map.get(sid, []))),
                    matched_topics=list(dict.fromkeys(section_topics.get(sid, []))),
                    resolved_cross_references=cross_refs,
                    diagnostics=bd,
                )
            )

        fusion_ms = timer.mark("fusion")
        total_ms = timer.total_ms()
        sem_ready = self._semantic_engine.ensure_loaded()
        eff_mode = (
            f"{request.mode}_lexical_fallback"
            if request.mode in ("hybrid", "hybrid_constrained", "semantic_faiss") and not sem_ready
            else request.mode
        )

        return PolicyRetrievalResult(
            original_query=request.query,
            normalized_query=norm.normalized_query,
            detected_topics=list(dict.fromkeys(detected_topics)),
            product_category_context=request.product_category_hint,
            policy_gap_signals=gap_signals,
            candidates=candidates,
            retrieval_mode=eff_mode,
            latency_ms=total_ms,
            diagnostics=RetrievalDiagnostics(
                normalization_ms=norm_ms,
                entity_resolution_ms=ent_ms,
                lexical_ms=lex_ms,
                query_embedding_ms=q_emb_ms,
                semantic_ms=sem_ms,
                fusion_ms=fusion_ms,
                total_latency_ms=total_ms,
                fts5_available=self._lexical_engine.fts5_available,
                semantic_available=sem_ready,
                embedding_model_id=self._semantic_engine.provider.info.model_id
                if self._semantic_engine.provider.is_available
                else None,
                warnings=list(dict.fromkeys(warnings)),
            ),
        )
