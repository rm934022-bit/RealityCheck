"""Policy verification against authoritative SQLite policy_sections and Policy 3.1 warranty rules."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.decision.variant_fact_agreement import extract_authoritative_field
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

        # Policy 3.1 check: "no brand warranty" claim is ONLY valid if cited products truly lack warranty_months
        if "3.1" in clean_secs and re.search(r"\bno\s+brand\s+warranty\b", answer_text or "", re.IGNORECASE):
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
            claims_checked=checked,
            claims_verified=verified,
            claims_blocked=blocked,
        )
