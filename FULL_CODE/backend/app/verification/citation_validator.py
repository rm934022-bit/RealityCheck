"""CitationValidator enforcing valid product IDs, policy subsections, and MAX_CITED_PRODUCTS <= 10."""

from __future__ import annotations

from app.core.config import MAX_CITED_PRODUCTS
from app.repositories.policy_repository import normalize_section_identifier
from app.schemas.submission import FinalAction


class CitationValidator:
    """Validates product and policy citations before response serialization."""

    def __init__(self, *, valid_product_ids: set[str], valid_policy_sections: set[str]) -> None:
        self._valid_pids = valid_product_ids
        self._valid_psections = valid_policy_sections

    def validate_and_repair(
        self,
        *,
        action: FinalAction,
        cited_product_ids: list[str],
        cited_policy_sections: list[str],
    ) -> tuple[list[str], list[str], list[str]]:
        adjustments: list[str] = []

        if action == FinalAction.REFUSE:
            if cited_product_ids or cited_policy_sections:
                adjustments.append("Cleared citations on FinalAction.REFUSE.")
            return [], [], adjustments

        clean_pids: list[str] = []
        for pid in cited_product_ids:
            cleaned = pid.strip()
            if cleaned not in self._valid_pids:
                adjustments.append(f"Removed non-existent product citation {cleaned!r}.")
                continue
            if cleaned not in clean_pids:
                clean_pids.append(cleaned)
            if len(clean_pids) >= MAX_CITED_PRODUCTS:
                if len(cited_product_ids) > MAX_CITED_PRODUCTS:
                    adjustments.append(f"Truncated cited_product_ids to official limit {MAX_CITED_PRODUCTS}.")
                break

        clean_secs: list[str] = []
        for sec in cited_policy_sections:
            norm = normalize_section_identifier(sec)
            if not norm or norm not in self._valid_psections:
                adjustments.append(f"Removed invalid policy section citation {sec!r}.")
                continue
            if norm not in clean_secs:
                clean_secs.append(norm)

        return clean_pids, clean_secs, adjustments
