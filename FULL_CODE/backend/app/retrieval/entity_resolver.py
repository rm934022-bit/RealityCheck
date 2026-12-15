"""EntityResolver resolving SKUs, brands, product lines, colours, and materials with RapidFuzz."""

from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz

from app.retrieval.contracts import ResolvedEntity
from app.retrieval.lexicon import CatalogueLexicon
from app.retrieval.normalizer import CONVERSATIONAL_STOPWORDS, NEGATION_TOKENS, NormalizedQuery, compact_alnum

# Common English/Hinglish non-entity words excluded from fuzzy brand/product-line candidate spans
# (kept local inside app.retrieval so retrieval never imports app.intelligence, avoiding circular imports in FAISS worker)
_NON_ENTITY_FUZZY_BLOCKLIST: frozenset[str] = frozenset(
    CONVERSATIONAL_STOPWORDS
    | NEGATION_TOKENS
    | {
        "kitne", "kitna", "kitni", "kaunsa", "kaunsi", "konsa", "konsi", "kya", "kaise", "kab",
        "kaha", "kahan", "kyun", "hoga", "hogi", "tha", "wali", "wala", "wale", "chahiye",
        "dikhao", "dikha", "dikhana", "batao", "bata", "milega", "milegi", "milta", "milti",
        "milte", "mil", "jayega", "jayegi", "andar", "upar", "zyada", "jyada", "kam", "tak",
        "sasta", "sasti", "saste", "mehenga", "mehnga", "mehengi", "sabse", "sirf", "keval",
        "farak", "antar", "daam", "kimat", "keemat", "kharab", "tuta", "khol", "wapas", "paisa",
        "alag", "lagega", "karu", "kare", "sakte", "sakti", "iska", "uska", "iske", "uske",
        "inme", "isme", "dono", "wahi", "wohi", "pehle", "baad", "badha", "ghata", "moti",
        "mota", "bhari", "bhaari", "halka", "bada", "chota", "lamba", "paani", "pani", "ghar",
        "dho", "dhona", "bacchon", "bachon", "payal", "chappal", "pankha", "pankhas", "dabba",
        "dabbas", "chadar", "chadars", "rupaye", "rupaiye", "ya", "aur", "rang", "kapda",
        "juta", "jutas", "joota", "jootas", "chappals", "fans", "fan",
        "price", "rate", "cost", "costs", "stock", "available", "under", "below", "above",
        "cheapest", "costliest", "options", "warranty",
        "return", "refund", "exchange", "delivery", "shipping", "cancel", "coupon", "discount",
        "cotton", "blend", "silk", "polyester", "leather", "steel", "stainless", "plastic", "rubber",
        "natural", "running", "walking", "formal", "school", "casual", "shoes", "shoe", "shirt",
        "t-shirt", "kurta", "kurti", "saree", "jeans", "jacket", "bedsheet", "bottle", "water",
        "resistant", "waterproof", "charger", "cable", "earbuds", "earphones", "speaker", "mouse",
        "keyboard", "power", "bank", "kettle", "fryer", "mixer", "grinder", "toaster", "heater",
        "yoga", "mat", "football", "cricket", "racket", "gloves", "blocks", "puzzle", "pack",
        "pieces", "size", "king", "queen", "single", "double", "men", "women", "boys", "girls", "kids",
        "bluetooth", "wireless", "wired", "printed", "solid", "checked", "striped", "embroidered",
        "lunch", "box", "container", "cooker", "frying", "face", "wash", "hair", "oil", "balm",
        "lotion", "shampoo", "sunscreen", "trimmer", "duffel", "backpack", "trolley", "wallet",
        "sleeve", "laptop", "mobile", "stand", "fountain", "notebook", "calculator", "silver",
        "black", "white", "blue", "navy", "teal", "green", "red", "pink", "purple", "lavender",
        "orange", "yellow", "brown", "grey", "beige", "maroon", "mustard", "charcoal", "cream",
        "olive", "peach", "rust", "tan",
    }
)


@dataclass(frozen=True)
class EntityResolverConfig:
    """Configurable similarity thresholds and ambiguity margins (scores on [0..100] scale)."""

    min_token_len_for_fuzzy: int = 5
    brand_fuzzy_threshold: float = 83.0
    product_line_scoped_fuzzy_threshold: float = 83.0
    product_line_global_fuzzy_threshold: float = 90.0
    ambiguity_margin: float = 4.0


class EntityResolver:
    """Resolves SKUs, brands, product lines, colours, and materials without forcing weak matches."""

    def __init__(
        self,
        lexicon: CatalogueLexicon,
        config: EntityResolverConfig | None = None,
    ) -> None:
        self._lex = lexicon
        self._cfg = config or EntityResolverConfig()
        self._materials_desc = sorted(self._lex.materials, key=lambda s: (-len(s.split()), -len(s)))
        self._colours_desc = sorted(self._lex.colours, key=lambda s: (-len(s.split()), -len(s)))

    def resolve(self, normalized: NormalizedQuery) -> list[ResolvedEntity]:
        entities: list[ResolvedEntity] = []
        if not normalized.all_tokens:
            return entities

        consumed_indices: set[int] = set()
        tokens = normalized.all_tokens

        # 1. Exact Product ID (SKU-...)
        for sku in normalized.explicit_product_ids:
            canon_sku = self._lex.product_id_lower_map.get(sku.lower())
            if canon_sku:
                entities.append(
                    ResolvedEntity(
                        entity_type="product_id",
                        canonical_value=canon_sku,
                        candidate_values=[canon_sku],
                        match_method="exact_product_id",
                        similarity_score=100.0,
                        is_ambiguous=False,
                        matched_span=sku,
                    )
                )
                for i, tok in enumerate(tokens):
                    if tok.lower() == sku.lower():
                        consumed_indices.add(i)

        # 2. Brand resolution (exact / multi-token compact -> fuzzy RapidFuzz)
        resolved_brands: list[str] = []
        # 2a. Check 2-token and 1-token exact/compact brand aliases first
        for win_len in (2, 1):
            for idx in range(len(tokens) - win_len + 1):
                if any((idx + k) in consumed_indices for k in range(win_len)):
                    continue
                span_tokens = tokens[idx : idx + win_len]
                span_text = " ".join(span_tokens)
                span_compact = compact_alnum(span_text)
                canon_brand = self._lex.brand_alias_map.get(span_text.lower()) or self._lex.brand_alias_map.get(
                    span_compact
                )
                if canon_brand:
                    method = "exact_brand" if win_len == 1 and span_text.lower() == canon_brand.lower() else "compact_brand"
                    entities.append(
                        ResolvedEntity(
                            entity_type="brand",
                            canonical_value=canon_brand,
                            candidate_values=[canon_brand],
                            match_method=method,
                            similarity_score=100.0,
                            is_ambiguous=False,
                            matched_span=span_text,
                        )
                    )
                    resolved_brands.append(canon_brand)
                    for k in range(win_len):
                        consumed_indices.add(idx + k)

        # 2b. Fuzzy brand matching via RapidFuzz when no exact brand was found on a candidate token
        if not resolved_brands:
            for idx, tok in enumerate(tokens):
                if idx in consumed_indices:
                    continue
                if len(tok) < self._cfg.min_token_len_for_fuzzy or tok in _NON_ENTITY_FUZZY_BLOCKLIST:
                    continue
                if tok.isdigit() or tok in self._lex.product_line_alias_map:
                    continue

                scored_brands: list[tuple[float, str]] = []
                for brand in self._lex.brands:
                    b_low = brand.lower()
                    # Guard against huge length ratio differences
                    if abs(len(tok) - len(b_low)) > 2:
                        continue
                    sim = float(fuzz.ratio(tok, b_low))
                    if sim >= self._cfg.brand_fuzzy_threshold:
                        scored_brands.append((sim, brand))

                if scored_brands:
                    scored_brands.sort(key=lambda x: (-x[0], x[1]))
                    best_score, best_brand = scored_brands[0]
                    near_ties = [
                        b for s, b in scored_brands if (best_score - s) <= self._cfg.ambiguity_margin
                    ]
                    entities.append(
                        ResolvedEntity(
                            entity_type="brand",
                            canonical_value=best_brand,
                            candidate_values=near_ties,
                            match_method="fuzzy_rapidfuzz_brand",
                            similarity_score=round(best_score, 2),
                            is_ambiguous=(len(near_ties) > 1),
                            matched_span=tok,
                        )
                    )
                    resolved_brands.extend(near_ties)
                    consumed_indices.add(idx)
                    break

        # 3. Product-line resolution (3-token, 2-token, and 1-token windows: exact/decomposed/compact -> fuzzy)
        found_product_line = False
        for win_len in (3, 2, 1):
            for idx in range(len(tokens) - win_len + 1):
                if any((idx + k) in consumed_indices for k in range(win_len)):
                    continue
                span_tokens = tokens[idx : idx + win_len]
                if all(t in _NON_ENTITY_FUZZY_BLOCKLIST for t in span_tokens):
                    continue
                span_text = " ".join(span_tokens)
                span_compact = compact_alnum(span_text)
                if len(span_compact) < 3:
                    continue

                matched_lines = list(
                    dict.fromkeys(
                        self._lex.product_line_alias_map.get(span_text.lower(), [])
                        + self._lex.product_line_alias_map.get(span_compact, [])
                    )
                )
                if not matched_lines:
                    continue

                # Scope by resolved brand if available
                if resolved_brands:
                    scoped = [
                        ln
                        for ln in matched_lines
                        if any(b in self._lex.product_lines[ln].brands for b in resolved_brands)
                    ]
                    if scoped:
                        matched_lines = scoped

                # Prefer more specific full line (e.g. 'DriftEdge 900' over 'DriftEdge') when matched on the same span
                matched_lines.sort(key=lambda ln: (-len(ln), ln))
                primary_line = matched_lines[0]
                entry = self._lex.product_lines[primary_line]
                all_brands_for_line = sorted(
                    {b for ln in matched_lines for b in self._lex.product_lines[ln].brands}
                )
                if resolved_brands:
                    all_brands_for_line = [b for b in all_brands_for_line if b in resolved_brands] or all_brands_for_line

                method = (
                    "exact_product_line"
                    if span_text.lower() == primary_line.lower()
                    else "decomposed_compact_product_line"
                )
                entities.append(
                    ResolvedEntity(
                        entity_type="product_line",
                        canonical_value=primary_line,
                        parent_brand=all_brands_for_line[0] if len(all_brands_for_line) == 1 else None,
                        parent_category=entry.categories[0] if len(entry.categories) == 1 else None,
                        candidate_values=matched_lines,
                        match_method=method,
                        similarity_score=100.0,
                        is_ambiguous=(len(all_brands_for_line) > 1 or len(matched_lines) > 1),
                        matched_span=span_text,
                    )
                )
                found_product_line = True
                for k in range(win_len):
                    consumed_indices.add(idx + k)

        # 3b. Fuzzy product-line matching (e.g. minor typos in product-line names, scoped to resolved brand when present)
        if not found_product_line:
            candidate_line_names = (
                [
                    ln
                    for ln, entry in self._lex.product_lines.items()
                    if any(b in entry.brands for b in resolved_brands)
                ]
                if resolved_brands
                else list(self._lex.product_lines.keys())
            )
            threshold = (
                self._cfg.product_line_scoped_fuzzy_threshold
                if resolved_brands
                else self._cfg.product_line_global_fuzzy_threshold
            )

            best_fuzzy_hit: tuple[float, str, list[str], str, tuple[int, ...]] | None = None
            for win_len in (2, 1):
                for idx in range(len(tokens) - win_len + 1):
                    if any((idx + k) in consumed_indices for k in range(win_len)):
                        continue
                    span_tokens = tokens[idx : idx + win_len]
                    if all(t in _NON_ENTITY_FUZZY_BLOCKLIST for t in span_tokens):
                        continue
                    span_text = " ".join(span_tokens)
                    span_comp = compact_alnum(span_text)
                    if len(span_comp) < self._cfg.min_token_len_for_fuzzy or span_comp.isdigit():
                        continue

                    scored_lines: list[tuple[float, str]] = []
                    for ln in candidate_line_names:
                        ln_comp = compact_alnum(ln)
                        if abs(len(span_comp) - len(ln_comp)) > 2:
                            continue
                        sim = float(fuzz.ratio(span_comp, ln_comp))
                        if sim >= threshold:
                            scored_lines.append((sim, ln))

                    if scored_lines:
                        scored_lines.sort(key=lambda x: (-x[0], -len(x[1]), x[1]))
                        top_s, top_ln = scored_lines[0]
                        ties = [
                            ln for s, ln in scored_lines if (top_s - s) <= self._cfg.ambiguity_margin
                        ]
                        if best_fuzzy_hit is None or top_s > best_fuzzy_hit[0]:
                            best_fuzzy_hit = (
                                top_s,
                                top_ln,
                                ties,
                                span_text,
                                tuple(idx + k for k in range(win_len)),
                            )

            if best_fuzzy_hit is not None:
                top_s, top_ln, ties, span_text, idxs = best_fuzzy_hit
                entry = self._lex.product_lines[top_ln]
                entities.append(
                    ResolvedEntity(
                        entity_type="product_line",
                        canonical_value=top_ln,
                        parent_brand=entry.brands[0] if len(entry.brands) == 1 else None,
                        parent_category=entry.categories[0] if len(entry.categories) == 1 else None,
                        candidate_values=ties,
                        match_method="fuzzy_rapidfuzz_product_line",
                        similarity_score=round(top_s, 2),
                        is_ambiguous=(len(ties) > 1 or len(entry.brands) > 1),
                        matched_span=span_text,
                    )
                )
                for k_idx in idxs:
                    consumed_indices.add(k_idx)

        # 4. Exact Material & Colour entity resolution (longest phrase first so 'cotton blend' != 'cotton', 'navy' != 'blue')
        q_padded = f" {normalized.normalized_query} "
        taken_char_spans: list[tuple[int, int]] = []

        def _span_free(start: int, end: int) -> bool:
            return all(end <= s or start >= e for s, e in taken_char_spans)

        for mat in self._materials_desc:
            needle = f" {mat.lower()} "
            pos = q_padded.find(needle)
            if pos != -1 and _span_free(pos + 1, pos + len(needle) - 1):
                # Avoid classifying brand 'Ironnest' or appliance 'steam iron' as material 'iron'
                if mat.lower() == "iron" and "cast iron" not in normalized.normalized_query:
                    continue
                taken_char_spans.append((pos + 1, pos + len(needle) - 1))
                entities.append(
                    ResolvedEntity(
                        entity_type="material",
                        canonical_value=mat,
                        candidate_values=[mat],
                        match_method="exact_material",
                        similarity_score=100.0,
                        is_ambiguous=False,
                        matched_span=mat.lower(),
                    )
                )

        for col in self._colours_desc:
            needle = f" {col.lower()} "
            pos = q_padded.find(needle)
            while pos != -1:
                if _span_free(pos + 1, pos + len(needle) - 1):
                    taken_char_spans.append((pos + 1, pos + len(needle) - 1))
                    entities.append(
                        ResolvedEntity(
                            entity_type="colour",
                            canonical_value=col,
                            candidate_values=[col],
                            match_method="exact_colour",
                            similarity_score=100.0,
                            is_ambiguous=False,
                            matched_span=col.lower(),
                        )
                    )
                    break
                pos = q_padded.find(needle, pos + 1)

        return entities
