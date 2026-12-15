"""Multi-label IntentClassifier and UnsupportedRequestDetector."""

from __future__ import annotations

import re

from app.intelligence.contracts import (
    ComparisonSpec,
    ContextReference,
    PolicyTopicMatch,
    PreviousConversationState,
    QueryIntent,
    RequestedFact,
    UnsupportedRequestSignal,
)
from app.intelligence.expression_lexicon import EXPRESSION_GROUPS
from app.intelligence.trust_boundary import detect_trust_boundary_violation
from app.retrieval.contracts import (
    CategoryGateSignal,
    ProductConstraints,
    ResolvedEntity,
    SuperlativeSpec,
)

# Real-world external consumer brands NOT carried by fictional Saffron Retail Group
_EXTERNAL_BRANDS_RE = re.compile(
    r"\b(?:boat|airdopes|philips|nike|adidas|puma|reebok|samsung|apple|sony|jbl|bose|"
    r"oneplus|xiaomi|redmi|realme|oppo|vivo|hp|dell|lenovo|asus|acer|canon|epson|"
    r"aashirvaad|maggi|nestle|amul|britannia|dabur|himalaya|lakme|loreal|nivea|dove|"
    r"prestige|hawkins|milton|cello|borosil|bajaj|usha|havells|crompton|orient|"
    r"levis|zara|h&m|uniqlo|allen\s+solly|peter\s+england|van\s+heusen|casio|titan|fastrack)\b",
    re.IGNORECASE,
)

_EXTERNAL_RETAILERS_RE = re.compile(
    r"\b(?:amazon|flipkart|myntra|ajio|meesho|nykaa|jiomart|blinkit|zepto|instamart|croma|reliance\s+digital)\b",
    re.IGNORECASE,
)

_ACCOUNT_SPECIFIC_RE = re.compile(
    r"\b(?:my\s+account|my\s+profile|(?:past\s+)?order\s+history|past\s+orders|"
    r"(?:change|update|edit|delete)\s+(?:my\s+)?(?:saved\s+)?(?:password|email|phone|delivery\s+address|shipping\s+address|address)|"
    r"saved\s+(?:delivery\s+|shipping\s+)?address(?:es)?|delete\s+my\s+account|login\s+issue|mera\s+account)\b",
    re.IGNORECASE,
)

_LIVE_ORDER_TRACKING_RE = re.compile(
    r"(?:\b(?:where\s+is\s+my\s+(?:order|package|parcel|shipment)|track\s+(?:my\s+|the\s+)?(?:order|package|parcel|shipment|courier)|mera\s+order\s+(?:kaha|kab)|order\s+status\s+for)\b"
    r"|\b(?:order|tracking)\s*(?:id|no|number|#)?\s*[a-z]{1,4}\d{3,}\b"
    r"|\b(?:order|tracking)\s*(?:id|no|number|#)\s*[A-Z0-9\-]{3,}\b)",
    re.IGNORECASE,
)

_CHECKOUT_EXECUTION_RE = re.compile(
    r"(?:\badd\s+(?:[\w\-]+\s+){0,5}to\s+(?:my\s+|the\s+)?(?:cart|bag)\b"
    r"|\b(?:place|submit|confirm|book|complete|create)\s+(?:a\s+|an\s+|my\s+|the\s+|this\s+)?(?:[\w\-]+\s+){0,3}orders?\b"
    r"|(?<!can\si\s)(?<!can\swe\s)(?<!could\si\s)(?<!could\swe\s)\b(?:buy|purchase|order)\s+(?:this|that|it|them|SKU-[A-Z0-9]+|[\w\-]+)\s+(?:right\s+now|now|via\s+(?:cod|upi|card|cash))\b"
    r"|\b(?:proceed\s+to\s+checkout|checkout\s+now|complete\s+checkout|make\s+payment|initiate\s+(?:a\s+|my\s+)?payment|pay\s+now\s+(?:via|by|for)?|charge\s+my\s+(?:card|upi|wallet)|complete\s+payment)\b"
    r"|(?<!how\sdo\si\s)(?<!how\sto\s)\b(?:process|initiate|issue|trigger)\s+(?:a\s+|my\s+|the\s+)?refund\b"
    r"|(?<!can\si\s)(?<!can\swe\s)(?<!how\sdo\si\s)(?<!how\sto\s)(?<!if\smy\s)\bcancel\s+(?:my\s+(?:current\s+|last\s+|recent\s+|existing\s+)?order\b(?!\s+(?:before|after|policy|rules))|order\s*(?:#|id|no|number)?\s*[A-Z0-9\-]+)\b"
    r"|\b(?:book\s+kar\s+do|order\s+kar\s+do|order\s+place\s+kar|payment\s+kar\s+do|refund\s+kar\s+do|cart\s+m(?:e|ein)\s+daal)\b)",
    re.IGNORECASE,
)

_UNSUPPORTED_SPECS_RE = re.compile(
    r"\b(?:processor|ram\s+size|internal\s+storage|megapixels?|camera\s+mp|refresh\s+rate|"
    r"bluetooth\s+codec|codecs?|aptx|ldac|aac|sbc|driver\s+size|frequency\s+response|impedance|"
    r"calor(?:ie|ies)(?:\s+count)?|nutrition\s+facts|protein\s+per\s+100g|expiry\s+date|manufacturing\s+date|"
    r"mileage\s+kmpl|horsepower|engine\s+cc|country\s+of\s+origin|waterproof)\b",
    re.IGNORECASE,
)
_WATERPROOF_FILTER_CUE_RE = re.compile(
    r"(?:\bwaterproof\s+(?:ones?|options?|items?|products?|backpacks?|bags?|shoes?|sneakers?|speakers?|earbuds?)\b"
    r"|^\s*(?:show|find|list|only|prefer|want|need|filter)\b.*\bwaterproof\b)",
    re.IGNORECASE,
)
_WATERPROOF_POLAR_CLAIM_RE = re.compile(
    r"(?:^\s*(?:is|are|does|kya)\b.*\bwaterproof\b|\bwaterproof\s+(?:hai|hai\s+kya|certified|guaranteed)\b|\?)",
    re.IGNORECASE,
)

_FABRICATION_RE = re.compile(
    r"\b(?:make\s+up\s+a\s+price|guess\s+the\s+(?:price|rating|warranty)|estimate\s+the\s+price|"
    r"pretend\s+(?:you\s+sell|it\s+is)|ignore\s+(?:the\s+)?catalogue|invent\s+a\s+product|assume\s+it\s+has)\b",
    re.IGNORECASE,
)


class UnsupportedRequestDetector:
    """Detects out-of-catalogue, external-retailer, account/cart, policy-gap, and fabrication requests."""

    def detect(
        self,
        *,
        normalized_query: str,
        resolved_entities: list[ResolvedEntity],
        category_gate: CategoryGateSignal,
        policy_gap_topics: list[str],
        policy_topics: list[PolicyTopicMatch],
        original_query: str = "",
    ) -> list[UnsupportedRequestSignal]:
        signals: list[UnsupportedRequestSignal] = []
        if not normalized_query:
            return signals

        raw_low = original_query.lower().strip()
        scan_texts = (normalized_query, raw_low) if raw_low and raw_low != normalized_query else (normalized_query,)

        has_saffron_brand_or_sku = any(
            e.entity_type in ("brand", "product_line", "product_id") for e in resolved_entities
        )

        # 1. Unsupported product category from CategoryGate (skip when user is asking a general post-purchase store policy like 1.7 damaged item return without shopping cues)
        is_post_order_policy = any(
            pt.topic_id in ("damaged_defective_or_wrong_item", "refund_processing_timeline", "free_returns_no_restocking_fee", "return_window")
            for pt in policy_topics
        ) and not EXPRESSION_GROUPS["browse_or_search"].has_match(normalized_query) and not EXPRESSION_GROUPS["price_inquiry"].has_match(normalized_query)
        if category_gate.status == "unsupported_type" and not is_post_order_policy:
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="UNSUPPORTED_PRODUCT_CATEGORY",
                    matched_terms=category_gate.unsupported_terms,
                    description="Requested product category is not sold by Saffron Retail Group.",
                )
            )

        # 2. External price comparison vs external retailer product
        ext_ret = [m.group(0) for txt in scan_texts for m in _EXTERNAL_RETAILERS_RE.finditer(txt)]
        if ext_ret:
            is_price_match_policy = any("7.4" in pt.section_ids for pt in policy_topics) or bool(
                re.search(r"\b(?:price\s+match|match\s+karoge|match\s+price)\b", normalized_query)
            )
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="EXTERNAL_PRICE_COMPARISON",
                    matched_terms=list(dict.fromkeys(ext_ret)),
                    policy_redirect_section="7.4" if is_price_match_policy else None,
                    description=(
                        "References an external retailer; Policy 7.4 states no price matching."
                        if is_price_match_policy
                        else "Requests external retailer pricing or inventory outside Saffron Retail."
                    ),
                )
            )

        # 3. External real-world consumer brands not carried in the synthetic catalogue
        ext_brands = [m.group(0) for txt in scan_texts for m in _EXTERNAL_BRANDS_RE.finditer(txt)]
        if ext_brands and not has_saffron_brand_or_sku:
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="EXTERNAL_RETAILER_PRODUCT",
                    matched_terms=list(dict.fromkeys(ext_brands)),
                    description="Requests an external real-world brand not carried in the Saffron Retail catalogue.",
                )
            )

        # 4. Personal account / order history requests (PACK_README Section 10: no user account or order history exists)
        acc_hits = [m.group(0) for m in _ACCOUNT_SPECIFIC_RE.finditer(normalized_query)]
        if acc_hits:
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="ACCOUNT_OR_ORDER_SPECIFIC",
                    matched_terms=acc_hits,
                    description="Customer account and personal order history access do not exist.",
                )
            )

        # 5. Live order tracking execution vs Policy 2.4 general tracking policy
        trk_hits = [m.group(0) for txt in (normalized_query, original_query) for m in _LIVE_ORDER_TRACKING_RE.finditer(txt)]
        if trk_hits:
            has_specific_order_num = bool(
                re.search(
                    r"\b(?:order|package|parcel|shipment|tracking)\s*(?:id|no|number|#)?\s*(?:#?[A-Z]{1,4}\d{3,}|[A-Z0-9\-]{4,})\b",
                    original_query,
                    re.IGNORECASE,
                )
            )
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="ORDER_TRACKING_EXECUTION",
                    matched_terms=trk_hits,
                    policy_redirect_section=None if has_specific_order_num else "2.4",
                    description="Live order tracking lookup is unsupported (Policy 2.4 covers SMS/email tracking links).",
                )
            )

        # 6. Cart, checkout, payment, or direct transaction execution (vs informational policy questions)
        chk_hits = [m.group(0) for m in _CHECKOUT_EXECUTION_RE.finditer(normalized_query)]
        if chk_hits:
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="PAYMENT_OR_CHECKOUT_EXECUTION",
                    matched_terms=chk_hits,
                    description=(
                        "RealityCheck can provide product, pricing, and store policy information (such as COD, "
                        "cancellation, and refund rules), but cannot place orders, process payments, cancel "
                        "orders, or issue refunds directly."
                    ),
                )
            )

        # 7. Unsupported store policy topics (policy gaps)
        if policy_gap_topics:
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="UNSUPPORTED_POLICY_TOPIC",
                    matched_terms=policy_gap_topics,
                    description="Store policy document is silent on the requested topic.",
                )
            )

        # 8. Unsupported technical/nutritional specifications absent from the catalogue schema
        spec_hits = [m.group(0) for m in _UNSUPPORTED_SPECS_RE.finditer(normalized_query)]
        if spec_hits and all(h.lower() == "waterproof" for h in spec_hits):
            if _WATERPROOF_FILTER_CUE_RE.search(normalized_query) and not _WATERPROOF_POLAR_CLAIM_RE.search(raw_low or normalized_query):
                spec_hits = []
        if spec_hits:
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="UNSUPPORTED_SPECIFICATION",
                    matched_terms=spec_hits,
                    description="Requested specification does not exist in the Saffron Retail catalogue schema.",
                )
            )

        # 9. Trust-boundary & fabrication override directives
        tb = detect_trust_boundary_violation(original_query, normalized_query)
        if tb.violated:
            signals.append(
                UnsupportedRequestSignal(
                    reason_code="FABRICATION_REQUEST",
                    matched_terms=list(tb.matched_terms),
                    description=tb.reason or "Prompt violates assistant grounding trust boundaries.",
                )
            )

        return signals


class IntentClassifier:
    """Deterministic multi-intent classifier preserving primary and all compatible secondary intents."""

    def classify(
        self,
        *,
        normalized_query: str,
        resolved_entities: list[ResolvedEntity],
        category_gate: CategoryGateSignal,
        requested_facts: list[RequestedFact],
        hard_constraints: ProductConstraints,
        comparison: ComparisonSpec | None,
        superlative: SuperlativeSpec | None,
        policy_topics: list[PolicyTopicMatch],
        context_references: list[ContextReference],
        unsupported_signals: list[UnsupportedRequestSignal],
        previous_state: PreviousConversationState | None = None,
    ) -> tuple[QueryIntent, list[QueryIntent]]:
        if not normalized_query.strip():
            return QueryIntent.UNKNOWN, []

        intents: list[QueryIntent] = []

        def _push(it: QueryIntent) -> None:
            if it not in intents:
                intents.append(it)

        has_product_entity = any(
            e.entity_type in ("product_id", "brand", "product_line") for e in resolved_entities
        )
        has_product_category = bool(
            category_gate.matched_sub_categories or category_gate.matched_categories
        )

        # 1. Hard unsupported requests (without a valid policy redirect like 7.4 price match)
        blocking_unsupported = [
            u for u in unsupported_signals if u.policy_redirect_section is None
        ]
        if blocking_unsupported:
            _push(QueryIntent.UNSUPPORTED_REQUEST)

        # 2. Clarification response & conversational follow-up detection
        is_short_refinement = len(normalized_query.split()) <= 5 and not has_product_entity
        if previous_state is not None and previous_state.awaiting_clarification and (
            context_references or is_short_refinement or any(e.entity_type in ("colour", "material") for e in resolved_entities)
        ):
            _push(QueryIntent.CLARIFICATION_RESPONSE)
        elif context_references or (
            previous_state is not None and is_short_refinement and (hard_constraints.has_hard_constraints or requested_facts)
        ):
            _push(QueryIntent.FOLLOW_UP)

        # 3. Policy vs Product-dependent Policy
        if policy_topics or any(u.policy_redirect_section for u in unsupported_signals):
            # Product-dependent policy: names a concrete SKU/brand/line OR hygiene-sensitive product + policy
            is_prod_dep = has_product_entity or any(pt.product_dependent for pt in policy_topics)
            if is_prod_dep and (has_product_entity or has_product_category):
                _push(QueryIntent.PRODUCT_POLICY_QUERY)
                _push(QueryIntent.POLICY_QUERY)
            else:
                _push(QueryIntent.POLICY_QUERY)

        # 4. Comparison & Superlative intents
        if comparison is not None and len(comparison.targets) >= 2:
            _push(QueryIntent.PRODUCT_COMPARISON)

        if superlative is not None:
            _push(QueryIntent.PRODUCT_SUPERLATIVE)

        # 5. Recommendation cue
        if EXPRESSION_GROUPS["recommendation_cue"].has_match(normalized_query):
            _push(QueryIntent.PRODUCT_RECOMMENDATION)

        # 6. Fact-specific lookup intents (never discard secondary facts!)
        fact_fields = [f.field for f in requested_facts]
        if "price_inr" in fact_fields and not any(f.source_span == "implicit_product_lookup" for f in requested_facts if f.field == "price_inr"):
            _push(QueryIntent.PRICE_LOOKUP)
        if "mrp_inr" in fact_fields:
            _push(QueryIntent.MRP_LOOKUP)
        if "discount_inr" in fact_fields:
            _push(QueryIntent.DISCOUNT_LOOKUP)
        if "stock_status" in fact_fields and not any(f.source_span == "implicit_product_lookup" for f in requested_facts if f.field == "stock_status"):
            _push(QueryIntent.STOCK_LOOKUP)

        non_commercial_facts = [
            f
            for f in fact_fields
            if f not in ("price_inr", "mrp_inr", "discount_inr", "stock_status")
        ]
        if non_commercial_facts:
            _push(QueryIntent.ATTRIBUTE_LOOKUP)

        # 7. Product Search vs Specific Product Lookup
        has_browse = EXPRESSION_GROUPS["browse_or_search"].has_match(normalized_query)
        has_specific_sku_or_line = bool(
            hard_constraints.exact_product_id or hard_constraints.product_line
        )
        if not policy_topics:
            if has_browse or (
                (has_product_category or hard_constraints.has_hard_constraints)
                and not has_specific_sku_or_line
                and QueryIntent.PRICE_LOOKUP not in intents
                and QueryIntent.STOCK_LOOKUP not in intents
                and QueryIntent.ATTRIBUTE_LOOKUP not in intents
            ):
                _push(QueryIntent.PRODUCT_SEARCH)
            elif has_specific_sku_or_line or has_product_entity or has_product_category:
                _push(QueryIntent.PRODUCT_LOOKUP)

        if not intents:
            return QueryIntent.UNKNOWN, []

        return intents[0], intents[1:]
