"""Targeted ClarificationBuilder generating concise variant questions with cited candidates."""

from __future__ import annotations

from app.decision.contracts import DecisionResult
from app.response.product_answers import (
    format_field_value,
    humanize_field_label,
    humanize_stock,
)


class ClarificationBuilder:
    """Composes targeted clarification questions naming specific variant differences and options."""

    def compose(self, *, decision: DecisionResult) -> str:
        prods = decision.selected_products
        if decision.clarification_prompt_hint and len(prods) < 2:
            return decision.clarification_prompt_hint

        if len(prods) < 2:
            return (
                decision.clarification_prompt_hint
                or "Which specific product or variant from the Saffron Retail catalogue are you asking about?"
            )

        diff_field = (
            decision.clarification_options[0].differentiating_field
            if decision.clarification_options
            else "variant"
        )
        diff_label = humanize_field_label(diff_field)

        option_bullets: list[str] = []
        for p in prods[:8]:
            extra = ""
            if diff_field in p.attributes:
                extra = f" [{diff_label}: {format_field_value(diff_field, p.attributes[diff_field])}]"
            option_bullets.append(
                f"- {p.title} ({p.product_id}){extra} — ₹{p.price_inr}, {humanize_stock(p.stock_status.value)}"
            )

        if decision.clarification_prompt_hint:
            lead = decision.clarification_prompt_hint
        else:
            lead = (
                f"Multiple catalogue products match your request and differ in {diff_label}/details. "
                f"Which option do you mean?"
            )

        return lead + "\n" + "\n".join(option_bullets)
