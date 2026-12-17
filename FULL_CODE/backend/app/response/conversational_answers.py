"""Deterministic, varied, bilingual conversational response composer without invented facts."""

from __future__ import annotations

import re

from app.decision.contracts import DecisionResult
from app.decision.reason_codes import DecisionReasonCode
from app.intelligence.contracts import ConversationalIntent, QueryLanguage, QueryPlan

_EXPLICIT_CAPABILITY_EXEC_RE = re.compile(
    r"\b(?:place|buy|order|purchase|pay|payment|refund|cancel)\b",
    re.IGNORECASE,
)


def _is_hindi_or_hinglish(plan: QueryPlan) -> bool:
    if plan.detected_language in (QueryLanguage.HINGLISH, QueryLanguage.HINDI_DEVANAGARI, QueryLanguage.MIXED_SCRIPT):
        return True
    return bool(
        re.search(
            r"\b(?:namaste|namaskar|kaise|kya|haan|hanji|shukriya|dhanyawad|theek|thik|alvida|phir|madad|aap|tum)\b",
            plan.original_query,
            re.IGNORECASE,
        )
        or re.search(r"[\u0900-\u097F]", plan.original_query)
    )


def build_mixed_intent_opener(plan: QueryPlan) -> str:
    """Short natural acknowledgement prepended only when a substantive shopping/policy answer follows a social opener."""
    social = plan.leading_social_intent
    if social is None:
        return ""
    span_low = (plan.leading_social_span or "").lower()
    hi_lang = _is_hindi_or_hinglish(plan)

    if social == ConversationalIntent.GREETING:
        if "morning" in span_low or span_low == "gm":
            return "Good morning! "
        if "afternoon" in span_low:
            return "Good afternoon! "
        if "evening" in span_low or span_low == "ge":
            return "Good evening! "
        if "namaste" in span_low or "namaskar" in span_low or hi_lang:
            return "Namaste! "
        return "Hi! "
    if social == ConversationalIntent.GRATITUDE:
        return "Bilkul — " if hi_lang else "You're welcome! "
    if social == ConversationalIntent.ACKNOWLEDGEMENT:
        return "Theek hai — " if hi_lang else "Sure! "
    return ""


class ConversationalAnswerComposer:
    """Renders natural English, Hindi, and Hinglish responses for non-shopping conversational intents."""

    def compose(self, *, plan: QueryPlan, decision: DecisionResult, turn: int = 1) -> str:
        hi = _is_hindi_or_hinglish(plan)
        rc = decision.reason_code
        idx = max(0, turn - 1)
        active_cat = plan.hard_constraints.sub_category or plan.hard_constraints.category
        orig_low = plan.original_query.lower()

        if rc == DecisionReasonCode.CONVERSATIONAL_GREETING:
            if "morning" in orig_low or orig_low.strip() == "gm":
                return "Good morning! Welcome to Saffron Retail Group. Tell me what you'd like to shop for or verify today."
            if "afternoon" in orig_low:
                return "Good afternoon! Welcome to Saffron Retail Group. What products, prices, or store policies can I check for you?"
            if "evening" in orig_low or orig_low.strip() == "ge":
                return "Good evening! Ready whenever you are—ask me about Saffron Retail products, comparisons, or store policies."
            if hi:
                variants_hi = [
                    "Namaste! Main RealityCheck hoon — Saffron Retail Group ka shopping assistant. Aap products, prices, specs, ya store policies English ya Hinglish mein pooch sakte hain.",
                    "Namaste! Batayein, Saffron Retail catalogue mein aaj kaunsa product ya policy check karni hai?",
                ]
                return variants_hi[idx % len(variants_hi)]
            variants_en = [
                "Hello! Welcome to Saffron Retail Group. Tell me what you're looking for—products, prices, comparisons, or store policies—and I'll check our catalogue.",
                "Hi there! How can I help you shop today? You can ask in English or Hinglish about catalogue items, specs, or store rules.",
                "Hey! Ready to help with Saffron Retail products, price checks, comparisons, or store policies. What would you like to explore?",
            ]
            return variants_en[idx % len(variants_en)]

        if rc == DecisionReasonCode.CONVERSATIONAL_FAREWELL:
            if hi:
                return "Shukriya aur alvida! Jab bhi Saffron Retail products ya policies check karni ho, wapas pooch lijiyega."
            variants = [
                "Goodbye! Feel free to come back anytime to check Saffron Retail products or store policies.",
                "Take care and thanks for visiting Saffron Retail Group! Happy shopping.",
            ]
            return variants[idx % len(variants)]

        if rc == DecisionReasonCode.CONVERSATIONAL_GRATITUDE:
            if hi:
                return "Aapka swagat hai! Agar aur kisi product ka price, stock, comparison ya store policy check karni ho to zaroor batayein."
            variants = [
                "You're welcome! Let me know if you'd like to refine your search, compare items, or check any store policies.",
                "Glad that helped! Feel free to ask about other Saffron Retail products or policy details anytime.",
            ]
            return variants[idx % len(variants)]

        if rc == DecisionReasonCode.CONVERSATIONAL_ACKNOWLEDGEMENT:
            if hi:
                return "Theek hai! Aage kaunsa product filter, price check, ya policy dekhni hai batayein."
            variants = [
                "Got it! Let me know how you'd like to filter further, compare options, or check another product or policy.",
                "Sounds good! Feel free to ask a follow-up question or start a new product search anytime.",
            ]
            return variants[idx % len(variants)]

        if rc == DecisionReasonCode.CONVERSATIONAL_SMALL_TALK:
            if hi:
                return "Main bilkul theek hoon, shukriya! Batayein aaj Saffron Retail catalogue mein kya dhoondh rahe hain?"
            return "I'm doing well, thanks for asking! What Saffron Retail products, specs, or store policies can I help you check today?"

        if rc == DecisionReasonCode.CONVERSATIONAL_IDENTITY:
            if hi:
                return (
                    "Main RealityCheck hoon — Saffron Retail Group ka grounded conversational shopping assistant. "
                    "Main catalogue records aur store policies verify karke hi product details batata hoon."
                )
            return (
                "I'm RealityCheck, Saffron Retail Group's grounded shopping assistant. "
                "I verify product prices, specifications, stock availability, and store policies directly against our official records."
            )

        if rc == DecisionReasonCode.CONVERSATIONAL_CAPABILITY:
            if _EXPLICIT_CAPABILITY_EXEC_RE.search(orig_low):
                return (
                    "I can help you browse the Saffron Retail catalogue, check exact selling prices, stock availability, specifications, "
                    "compare products, and explain shipping, COD, return, cancellation, and refund rules. "
                    "However, I cannot place orders, process payments, cancel orders, or execute refunds directly."
                )
            if hi:
                return (
                    "Main Saffron Retail Group ke 5,000 products search karne, price/MRP/discount/stock aur specifications check karne, "
                    "products compare karne, aur shipping, COD, return, warranty wa cancellation policies batane mein madad kar sakta hoon. "
                    "Main direct orders place nahi kar sakta, na hi payments, refunds ya order cancellations process kar sakta hoon."
                )
            return (
                "Here is what I can help you with for Saffron Retail Group:\n"
                "- Search and filter products by category, brand, budget, availability, or specifications\n"
                "- Check exact selling prices, MRP, discounts, ratings, and product warranty details\n"
                "- Compare products side by side and explain shipping, COD, return, and cancellation policies\n\n"
                "Please note: I provide verified catalogue and policy information only—I cannot place orders, process payments, issue refunds, or cancel existing orders."
            )

        if rc == DecisionReasonCode.CONVERSATIONAL_HELP:
            if hi:
                return (
                    "Aap mujhse English ya Hinglish mein kuch bhi pooch sakte hain — jaise: "
                    "'Running shoes budget ke andar dikhao', 'kisi product ki warranty ya specs kya hain?', ya 'Shipping free kab hoti hai?'. "
                    "Filters refine karne ke liye follow-up questions bhi pooch sakte hain."
                )
            return (
                "You can ask me in English or Hinglish about:\n"
                "- Product discovery & filters (e.g., \"Wireless earbuds in stock within budget\")\n"
                "- Specific SKU prices, specs, ratings, or comparisons (e.g., \"Compare two running shoes\")\n"
                "- Store policies (e.g., \"When is shipping free?\" or return, warranty & COD rules)\n"
                "- Multi-turn follow-ups (e.g., \"Only black ones\", \"Cheaper options\", \"More\")"
            )

        if rc == DecisionReasonCode.CONVERSATIONAL_APOLOGY:
            if hi:
                return "Koi baat nahi! Batayein main aapki kis shopping query ya store policy mein madad kar sakta hoon."
            return "No problem at all! Let me know what product, comparison, or store policy you'd like me to check."

        if rc == DecisionReasonCode.CONVERSATIONAL_FEEDBACK:
            if hi:
                return "Shukriya! Khushi hui sun ke. Aur kuch check karna ho to batayein!"
            return "Thank you! Glad that was helpful—let me know if there's anything else in our catalogue or policies I can check."

        # DecisionReasonCode.GENERAL_OUT_OF_SCOPE (FinalAction.REFUSE)
        _ = active_cat
        if hi:
            return (
                "Maaf kijiye, main sirf Saffron Retail Group ke product catalogue aur store policies par focused shopping assistant hoon — "
                "weather, news, coding ya general trivia jaise sawalon ke jawab nahi de sakta. "
                "Aap products, prices, specs, ya return/shipping policies ke baare mein pooch sakte hain."
            )
        return (
            "I'm RealityCheck, a shopping assistant dedicated strictly to Saffron Retail Group's product catalogue and store policies, "
            "so I can't assist with general topics such as weather, coding, trivia, or external recommendations. "
            "I'd be happy to help you search products, compare items, or check shipping, COD, and return policies instead."
        )
