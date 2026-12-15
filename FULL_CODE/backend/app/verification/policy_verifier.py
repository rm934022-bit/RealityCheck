"""Policy verification against authoritative SQLite policy_sections and Policy 3.1 warranty rules."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.decision.variant_fact_agreement import extract_authoritative_field
from app.intelligence.contracts import QueryPlan
from app.repositories.policy_repository import PolicyRepository, normalize_section_identifier
from app.schemas.api import ProductOut
from app.schemas.policy import PolicySection
from app.schemas.submission import FinalAction
from app.verification.contracts import ClaimVerificationResult, VerificationStatus


@dataclass
class PolicyVerificationResult:
    """Result of validating policy citations and Policy 3.1 / conditional policy rules."""

    clean_sections: list[str]
    claims: list[ClaimVerificationResult] = field(default_factory=list)
    adjustments: list[str] = field(default_factory=list)
    invalid_citations_detected: int = 0
    contradiction_detected: bool = False
    policy_verified: bool = True
    claims_checked: int = 0
    claims_verified: int = 0
    claims_blocked: int = 0


class PolicyVerifier:
    """Validates policy citations and Policy 3.1 missing-warranty semantics against PolicyRepository."""

    def __init__(self, policy_repo: PolicyRepository) -> None:
        self._sections: dict[str, PolicySection] = {
            s.section_id: s for s in policy_repo.list_sections()
        }

    @property
    def valid_sections(self) -> set[str]:
        return set(self._sections.keys())

    @property
    def policy_rupee_amounts(self) -> set[float]:
        return {
            float(amt)
            for s in self._sections.values()
            for amt in s.mentioned_rupee_amounts
        }

    def verify(
        self,
        *,
        action: FinalAction,
        cited_policy_sections: list[str],
        answer_text: str,
        cited_products_by_id: dict[str, ProductOut],
        plan: QueryPlan | None = None,
    ) -> PolicyVerificationResult:
        claims: list[ClaimVerificationResult] = []
        adjustments: list[str] = []
        clean_secs: list[str] = []
        invalid_cnt = 0
        checked = verified = blocked = 0
        contradiction = False

        if action == FinalAction.REFUSE:
            if cited_policy_sections:
                adjustments.append("PolicyVerifier cleared policy citations on FinalAction.REFUSE.")
            return PolicyVerificationResult(
                clean_sections=[],
                adjustments=adjustments,
            )

        for sec in cited_policy_sections:
            checked += 1
            norm = normalize_section_identifier(sec)
            if not norm or norm not in self._sections:
                invalid_cnt += 1
                blocked += 1
                msg = f"PolicyVerifier removed non-existent policy section {sec!r}."
                adjustments.append(msg)
                claims.append(
                    ClaimVerificationResult(
                        claim_type="policy_citation",
                        field=sec,
                        status=VerificationStatus.INVALID_CITATION,
                        blocked=True,
                        detail=msg,
                    )
                )
                continue
            if norm not in clean_secs:
                clean_secs.append(norm)
                verified += 1
                claims.append(
                    ClaimVerificationResult(
                        claim_type="policy_citation",
                        field=norm,
                        status=VerificationStatus.VERIFIED,
                        detail=f"Policy section {norm} verified against policy.md.",
                    )
                )

        # Policy-topic relevance & numeric condition check when QueryPlan identifies policy topic(s)
        policy_verified = True
        if action != FinalAction.REFUSE and plan is not None and clean_secs:
            expected_secs: set[str] = set()
            for pt in plan.policy_topics:
                for sid in pt.section_ids:
                    expected_secs.add(sid)
                    sec_obj = self._sections.get(sid)
                    if sec_obj:
                        expected_secs.update(sec_obj.referenced_sections)
            for u in plan.unsupported_signals:
                if u.policy_redirect_section:
                    expected_secs.add(u.policy_redirect_section)
            if any(rf.field == "warranty_months" for rf in plan.requested_facts):
                expected_secs.add("3.1")
            if plan.comparison and any(
                "warranty_months" in cf for cf in (plan.comparison.criterion_fields or [])
            ):
                expected_secs.add("3.1")

            if expected_secs:
                # Expand any parent section references (e.g. '6' from Policy 1.1) into child subsections ('6.1', '6.2', '6.3')
                expanded_expected = set(expected_secs)
                for sid in list(expected_secs):
                    sec_meta = self._sections.get(sid)
                    if sec_meta and sec_meta.is_parent:
                        for cand_id in self._sections:
                            if cand_id.startswith(f"{sid}."):
                                expanded_expected.add(cand_id)
                topic_aligned_secs: list[str] = []
                for sid in clean_secs:
                    checked += 1
                    if sid in expanded_expected:
                        verified += 1
                        topic_aligned_secs.append(sid)
                    else:
                        blocked += 1
                        invalid_cnt += 1
                        policy_verified = False
                        msg = (
                            f"PolicyVerifier rejected off-topic section {sid!r}: "
                            f"expected subset of {sorted(expanded_expected)!r}."
                        )
                        adjustments.append(msg)
                        claims.append(
                            ClaimVerificationResult(
                                claim_type="policy_relevance",
                                field=sid,
                                status=VerificationStatus.CONSTRAINT_VIOLATION,
                                blocked=True,
                                detail=msg,
                            )
                        )
                clean_secs = topic_aligned_secs

        # Validate Policy 2.1 shipping threshold condition if prose asserts free vs ₹49 on a rupee order amount
        ans_low = (answer_text or "").lower()
        if "2.1" in clean_secs:
            for amt_m in re.finditer(r"(?:order|worth|cart|at)\s*₹\s*([0-9][0-9,]*)", ans_low):
                checked += 1
                amt_v = int(amt_m.group(1).replace(",", ""))
                tail_ctx = ans_low[amt_m.end() : amt_m.end() + 80]
                says_free = bool(re.search(r"\b(?:shipping|delivery)\s+(?:is\s+)?free\b|\bfree\s+(?:shipping|delivery)\b", tail_ctx)) and not bool(re.search(r"\bnot\s+free\b", tail_ctx))
                says_fee = bool(re.search(r"₹\s*49\b|\bdelivery\s+(?:charge|fee)\s+applies\b", tail_ctx))
                if (amt_v < 499 and says_free) or (amt_v >= 499 and says_fee):
                    contradiction = True
                    policy_verified = False
                    blocked += 1
                    msg = f"PolicyVerifier blocked contradicted Policy 2.1 condition for ₹{amt_v}."
                    adjustments.append(msg)
                    claims.append(
                        ClaimVerificationResult(
                            claim_type="policy_condition",
                            field="2.1",
                            status=VerificationStatus.CONTRADICTED,
                            blocked=True,
                            detail=msg,
                        )
                    )
                else:
                    verified += 1

        # Policy 3.1 check: "no brand warranty" claim is ONLY valid if cited products truly lack warranty_months
        # (unless the text merely quotes Section 3.1 rule before stating the SKU's actual X-month brand warranty)
        states_concrete_months = bool(
            re.search(r"\b(?:brand\s+warranty\s+of\s+\d+\s+months|\d+[\s\-]?month(?:s)?\s+(?:brand\s+)?warranty)\b", answer_text or "", re.IGNORECASE)
        )
        if "3.1" in clean_secs and not states_concrete_months and re.search(r"\bno\s+brand\s+warranty\b", answer_text or "", re.IGNORECASE):
            for pid, prod in cited_products_by_id.items():
                checked += 1
                has_w, w_val = extract_authoritative_field(prod, "warranty_months")
                if has_w and w_val not in (None, 0):
                    contradiction = True
                    blocked += 1
                    msg = (
                        f"PolicyVerifier detected Policy 3.1 contradiction: {pid} actually has "
                        f"warranty_months={w_val}, cannot claim 'no brand warranty'."
                    )
                    adjustments.append(msg)
                    claims.append(
                        ClaimVerificationResult(
                            claim_type="warranty_policy_3_1",
                            product_id=pid,
                            field="warranty_months",
                            status=VerificationStatus.CONTRADICTED,
                            blocked=True,
                            detail=msg,
                        )
                    )
                else:
                    verified += 1
                    claims.append(
                        ClaimVerificationResult(
                            claim_type="warranty_policy_3_1",
                            product_id=pid,
                            field="warranty_months",
                            status=VerificationStatus.VERIFIED,
                            detail=f"Policy 3.1 missing warranty_months confirmed on {pid}.",
                        )
                    )

        return PolicyVerificationResult(
            clean_sections=clean_secs,
            claims=claims,
            adjustments=adjustments,
            invalid_citations_detected=invalid_cnt,
            contradiction_detected=contradiction,
            policy_verified=policy_verified and not contradiction,
            claims_checked=checked,
            claims_verified=verified,
            claims_blocked=blocked,
        )
