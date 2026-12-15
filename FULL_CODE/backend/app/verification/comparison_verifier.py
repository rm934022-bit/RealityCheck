"""Structured ComparisonVerifier checking direction, units, ties, percentages, and missing attributes."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from app.schemas.api import ProductOut
from app.verification.contracts import ClaimVerificationResult, VerificationStatus

_SKU_PAT = re.compile(r"\b(SKU-[A-Z0-9]{4,16})\b")

# Structured comparison predicates in assistant prose: (regex, candidate_keys, expected_op, label)
_DIRECTION_RULES: tuple[tuple[re.Pattern[str], tuple[str, ...], str, str], ...] = (
    (
        re.compile(r"\b(?:is\s+)?(?:cheaper|costs?\s+less|lower\s+(?:selling\s+)?price)\s+than\b", re.IGNORECASE),
        ("price_inr",),
        "lt",
        "price_inr",
    ),
    (
        re.compile(
            r"\b(?:is\s+)?(?:more\s+expensive|costlier|pricier|costs?\s+more|higher\s+(?:selling\s+)?price)\s+than\b",
            re.IGNORECASE,
        ),
        ("price_inr",),
        "gt",
        "price_inr",
    ),
    (
        re.compile(r"\b(?:is\s+)?(?:lighter|weighs?\s+less|lower\s+weight)\s+than\b", re.IGNORECASE),
        ("weight_g", "weight_kg"),
        "lt",
        "weight",
    ),
    (
        re.compile(r"\b(?:is\s+)?(?:heavier|weighs?\s+more|higher\s+weight)\s+than\b", re.IGNORECASE),
        ("weight_g", "weight_kg"),
        "gt",
        "weight",
    ),
    (
        re.compile(r"\b(?:has\s+)?(?:a\s+)?(?:higher\s+rating|better\s+rated|better\s+rating)\s+than\b", re.IGNORECASE),
        ("rating",),
        "gt",
        "rating",
    ),
    (
        re.compile(r"\b(?:has\s+)?(?:a\s+)?lower\s+rating\s+than\b", re.IGNORECASE),
        ("rating",),
        "lt",
        "rating",
    ),
    (
        re.compile(r"\b(?:has\s+)?(?:larger|bigger|higher|greater)\s+capacity\s+than\b", re.IGNORECASE),
        ("capacity_ml", "volume_ml", "capacity_l", "capacity_mah"),
        "gt",
        "capacity",
    ),
    (
        re.compile(r"\b(?:has\s+)?(?:smaller|lower|less)\s+capacity\s+than\b", re.IGNORECASE),
        ("capacity_ml", "volume_ml", "capacity_l", "capacity_mah"),
        "lt",
        "capacity",
    ),
    (
        re.compile(r"\b(?:has\s+)?(?:longer|more)\s+(?:brand\s+)?warranty\s+than\b", re.IGNORECASE),
        ("warranty_months",),
        "gt",
        "warranty_months",
    ),
)

_PCT_DIFF_RE = re.compile(
    r"([0-9]+(?:\.[0-9]+)?)\s*%\s*(?:cheaper|more\s+expensive|higher|lower|difference|less|more)",
    re.IGNORECASE,
)


def _extract_comparable_numeric(prod: ProductOut, keys: tuple[str, ...]) -> tuple[float | None, str | None]:
    """Return a normalized comparable float value with base unit across compatible attribute keys."""
    for k in keys:
        val: object = None
        if k == "price_inr":
            val = prod.price_inr
        elif k == "mrp_inr":
            val = prod.mrp_inr
        elif k == "discount_inr":
            val = prod.discount_inr
        elif k == "rating":
            val = prod.rating
        elif k in prod.attributes:
            val = prod.attributes.get(k)

        if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        fval = float(val)
        if k == "weight_kg":
            return fval * 1000.0, "g"
        if k == "weight_g":
            return fval, "g"
        if k == "capacity_l":
            return fval * 1000.0, "ml"
        if k in ("capacity_ml", "volume_ml"):
            return fval, "ml"
        return fval, k
    return None, None


@dataclass
class ComparisonVerificationResult:
    """Result of validating directional, unit-converted, tie, and percentage comparison claims."""

    comparison_verified: bool = True
    claims: list[ClaimVerificationResult] = field(default_factory=list)
    adjustments: list[str] = field(default_factory=list)
    claims_checked: int = 0
    claims_verified: int = 0
    claims_blocked: int = 0
    should_block: bool = False


class ComparisonVerifier:
    """Deterministic verifier for subject-operator-object comparison claims across products."""

    def verify(
        self,
        *,
        answer_text: str,
        cited_products_by_id: dict[str, ProductOut],
        cited_product_ids: list[str],
    ) -> ComparisonVerificationResult:
        res = ComparisonVerificationResult()
        if not answer_text or len(cited_product_ids) < 2:
            return res

        # Split lines/clauses so pairwise comparative sentences are checked unambiguously
        clauses = [c.strip() for c in re.split(r"[\n;]+|(?<=\.)\s+", answer_text) if c.strip()]
        for clause in clauses:
            for rx, attr_keys, expected_op, label in _DIRECTION_RULES:
                m = rx.search(clause)
                if not m:
                    continue
                left_skus = _SKU_PAT.findall(clause[: m.start()])
                right_skus = _SKU_PAT.findall(clause[m.end() :])
                if not left_skus or not right_skus:
                    continue
                subj_id = left_skus[-1]
                obj_id = right_skus[0]
                if subj_id == obj_id:
                    continue
                subj_p = cited_products_by_id.get(subj_id)
                obj_p = cited_products_by_id.get(obj_id)
                if subj_p is None or obj_p is None:
                    continue

                res.claims_checked += 1
                v_sub, u_sub = _extract_comparable_numeric(subj_p, attr_keys)
                v_obj, u_obj = _extract_comparable_numeric(obj_p, attr_keys)

                if v_sub is None or v_obj is None or u_sub != u_obj:
                    res.claims_blocked += 1
                    res.comparison_verified = False
                    res.should_block = True
                    msg = (
                        f"ComparisonVerifier blocked unsupported comparison ({label}): "
                        f"{subj_id}={v_sub} vs {obj_id}={v_obj}."
                    )
                    res.adjustments.append(msg)
                    res.claims.append(
                        ClaimVerificationResult(
                            claim_type="comparison_direction",
                            product_id=subj_id,
                            field=label,
                            status=VerificationStatus.UNSUPPORTED,
                            blocked=True,
                            detail=msg,
                        )
                    )
                    continue

                if math.isclose(v_sub, v_obj, abs_tol=1e-9):
                    ok = False
                    err_kind = f"values are equal ({v_sub})"
                elif expected_op == "lt":
                    ok = v_sub < v_obj
                    err_kind = f"expected {subj_id} ({v_sub}) < {obj_id} ({v_obj})"
                else:
                    ok = v_sub > v_obj
                    err_kind = f"expected {subj_id} ({v_sub}) > {obj_id} ({v_obj})"

                if ok:
                    res.claims_verified += 1
                    res.claims.append(
                        ClaimVerificationResult(
                            claim_type="comparison_direction",
                            product_id=subj_id,
                            field=label,
                            status=VerificationStatus.VERIFIED,
                            detail=f"Verified {subj_id} ({v_sub}) {expected_op} {obj_id} ({v_obj}) on {label}.",
                        )
                    )
                else:
                    res.claims_blocked += 1
                    res.comparison_verified = False
                    res.should_block = True
                    msg = f"ComparisonVerifier blocked contradicted {label} comparison: {err_kind}."
                    res.adjustments.append(msg)
                    res.claims.append(
                        ClaimVerificationResult(
                            claim_type="comparison_direction",
                            product_id=subj_id,
                            field=label,
                            status=VerificationStatus.CONTRADICTED,
                            blocked=True,
                            detail=msg,
                        )
                    )

        # Verify explicit percentage comparison statements if present
        pct_m = _PCT_DIFF_RE.search(answer_text)
        if pct_m and len(cited_product_ids) >= 2:
            p_a = cited_products_by_id.get(cited_product_ids[0])
            p_b = cited_products_by_id.get(cited_product_ids[1])
            if p_a is not None and p_b is not None and p_a.price_inr > 0 and p_b.price_inr > 0:
                res.claims_checked += 1
                got_pct = float(pct_m.group(1))
                hi = max(p_a.price_inr, p_b.price_inr)
                lo = min(p_a.price_inr, p_b.price_inr)
                pct_of_hi = ((hi - lo) / hi) * 100.0
                pct_of_lo = ((hi - lo) / lo) * 100.0
                if abs(got_pct - pct_of_hi) <= 1.5 or abs(got_pct - pct_of_lo) <= 1.5:
                    res.claims_verified += 1
                    res.claims.append(
                        ClaimVerificationResult(
                            claim_type="comparison_percentage",
                            status=VerificationStatus.VERIFIED,
                            detail=f"Verified percentage comparison {got_pct}% between ₹{lo} and ₹{hi}.",
                        )
                    )
                else:
                    res.claims_blocked += 1
                    res.comparison_verified = False
                    res.should_block = True
                    msg = (
                        f"ComparisonVerifier blocked wrong percentage {got_pct}% "
                        f"(expected ~{pct_of_hi:.1f}% or ~{pct_of_lo:.1f}%)."
                    )
                    res.adjustments.append(msg)
                    res.claims.append(
                        ClaimVerificationResult(
                            claim_type="comparison_percentage",
                            status=VerificationStatus.CONTRADICTED,
                            blocked=True,
                            detail=msg,
                        )
                    )

        return res
