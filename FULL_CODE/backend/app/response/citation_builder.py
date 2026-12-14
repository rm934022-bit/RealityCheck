"""CitationBuilder enforcing R3 product and policy citation precision and limits."""

from __future__ import annotations

from app.core.config import MAX_CITED_PRODUCTS
from app.decision.contracts import DecisionResult
from app.repositories.policy_repository import normalize_section_identifier
from app.schemas.submission import FinalAction


class CitationBuilder:
    """Selects valid, deduplicated product and policy citations within official scoring limits."""

    def __init__(self, *, valid_product_ids: set[str], valid_policy_sections: set[str]) -> None:
        self._valid_pids = valid_product_ids
        self._valid_psections = valid_policy_sections

    def build_citations(self, decision: DecisionResult) -> tuple[list[str], list[str]]:
        if decision.action == FinalAction.REFUSE:
            # Never cite irrelevant products on a refusal
            return [], []

        cited_products: list[str] = []
        for pid in decision.selected_product_ids:
            if pid in self._valid_pids and pid not in cited_products:
                cited_products.append(pid)
            if len(cited_products) >= MAX_CITED_PRODUCTS:
                break

        cited_policies: list[str] = []
        for raw_sec in decision.selected_policy_sections:
            norm_sec = normalize_section_identifier(raw_sec)
            if norm_sec in self._valid_psections and norm_sec not in cited_policies:
                cited_policies.append(norm_sec)

        return cited_products, cited_policies
