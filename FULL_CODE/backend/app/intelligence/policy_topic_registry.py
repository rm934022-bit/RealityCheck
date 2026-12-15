"""Reviewed PolicyTopicRegistry covering all 30 official Saffron Retail policy subsections."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PolicyTopicEntry:
    """Reviewed topic definition grounded in official policy.md subsections."""

    topic_id: str
    section_ids: tuple[str, ...]
    title: str
    product_dependent: bool
    applicable_categories: tuple[str, ...]
    applicable_sub_categories: tuple[str, ...]
    condition_notes: str
    patterns: tuple[re.Pattern[str], ...]
    priority: int = 10


def _p(*regexes: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(r, re.IGNORECASE) for r in regexes)


# Covers all 30 official subsections (1.1..1.7, 2.1..2.5, 3.1..3.4, 4.1..4.3, 5.1..5.2, 6.1..6.3, 7.1..7.5, 8.1)
POLICY_TOPICS: tuple[PolicyTopicEntry, ...] = (
    # Section 6: Hygiene & Non-returnable exceptions (highest priority when product category matches)
    PolicyTopicEntry(
        topic_id="hygiene_in_ear_audio_return",
        section_ids=("6.2", "1.7"),
        title="In-ear audio hygiene return restriction",
        product_dependent=True,
        applicable_categories=("Electronics Accessories",),
        applicable_sub_categories=("Wired Earphones", "Wireless Earbuds"),
        condition_notes="Cannot be returned once hygiene seal is broken, unless damaged/defective/wrong (Section 1.7).",
        patterns=_p(
            r"(?=.*\b(?:earbuds?|earphones?|in[\s\-]?ear)\b)(?=.*\b(?:returns?|returned|wapas|exchange|seal|khol|opened|broken|breaking)\b)",
        ),
        priority=30,
    ),
    PolicyTopicEntry(
        topic_id="hygiene_beauty_personal_care_return",
        section_ids=("6.1", "1.7"),
        title="Beauty & personal care opened-seal return restriction",
        product_dependent=True,
        applicable_categories=("Beauty & Personal Care",),
        applicable_sub_categories=(
            "Face Wash", "Shampoo", "Hair Oil", "Body Lotion", "Sunscreen", "Lip Balm", "Deodorants & Perfumes",
        ),
        condition_notes="Cannot be returned once seal is opened; unopened sealed items returnable within 30 days; damaged/wrong covered by 1.7.",
        patterns=_p(
            r"(?=.*\b(?:face\s+wash|shampoo|hair\s+oil|body\s+lotion|sunscreen|lip\s+balm|lipsticks?|deodorants?|perfumes?|beauty|cosmetics?)\b)"
            r"(?=.*\b(?:return|returnable|wapas|seal|khol|opened|used)\b)",
        ),
        priority=30,
    ),
    PolicyTopicEntry(
        topic_id="hygiene_damaged_exception",
        section_ids=("1.7",),
        title="Opened hygiene item arrived damaged or defective",
        product_dependent=True,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Even hygiene-restricted items are returnable/replaceable if they arrived damaged, defective, or wrong (Section 1.7).",
        patterns=_p(
            r"(?=.*\b(?:hygiene|opened|seal)\b)(?=.*\b(?:damaged|defective|wrong\s+item|broken)\b)",
        ),
        priority=29,
    ),
    PolicyTopicEntry(
        topic_id="hygiene_grooming_trimmer_return",
        section_ids=("6.3", "1.7"),
        title="Personal grooming trimmer return restriction",
        product_dependent=True,
        applicable_categories=("Beauty & Personal Care",),
        applicable_sub_categories=("Trimmers",),
        condition_notes="Beard trimmers cannot be returned once used, unless damaged/defective/wrong (Section 1.7).",
        patterns=_p(
            r"(?=.*\b(?:trimmers?)\b)(?=.*\b(?:return|wapas|used|use\s+kar|seal)\b)",
        ),
        priority=30,
    ),
    # Section 5: Cancellations (before vs after dispatch)
    PolicyTopicEntry(
        topic_id="cancellation_before_dispatch",
        section_ids=("5.1",),
        title="Order cancellation before dispatch",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Free cancellation any time before dispatch from My Orders; prepaid refunded per 1.5.",
        patterns=_p(
            r"(?=.*\b(?:cancel(?:s|led|ed|ling|lation)?)\b)(?=.*\b(?:before\s+dispatch|before\s+shipping|not\s+shipped|not\s+dispatched|dispatch\s+se\s+pehle|ship\s+se\s+pehle)\b)",
        ),
        priority=28,
    ),
    PolicyTopicEntry(
        topic_id="cancellation_after_dispatch",
        section_ids=("5.2",),
        title="Order cancellation after dispatch",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Cannot cancel once dispatched; refuse delivery or return after delivery per Section 1.",
        patterns=_p(
            r"(?=.*\b(?:cancel(?:s|led|ed|ling|lation)?)\b)(?!.*\bbefore\s+(?:dispatch|shipping)\b)"
            r"(?=.*\b(?:after\s+dispatch|after\s+shipping|already\s+(?:shipped|dispatched)|shipped|dispatched|ship\s+ho\s+gaya|nikal\s+gaya)\b)",
        ),
        priority=27,
    ),
    PolicyTopicEntry(
        topic_id="cancellation_general",
        section_ids=("5.1", "5.2"),
        title="General order cancellation rules",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Before dispatch free (5.1); after dispatch cannot cancel (5.2).",
        patterns=_p(r"\b(?:cancel\s+(?:an?\s+|my\s+)?order|order\s+cancel|cancellation\s+policy)\b"),
        priority=14,
    ),
    # Section 3: Warranty
    PolicyTopicEntry(
        topic_id="warranty_claim_procedure",
        section_ids=("3.4",),
        title="How to make a warranty claim",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Contact Saffron support (Section 8) with order number, description/photos, and keep invoice.",
        patterns=_p(
            r"(?=.*\bwarranty\b)(?=.*\b(?:claim|kaise|how\s+to|kharab|repair|service|defective|broken|stopped\s+working)\b)",
        ),
        priority=26,
    ),
    PolicyTopicEntry(
        topic_id="warranty_exclusions",
        section_ids=("3.3",),
        title="What warranty does not cover",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Excludes physical/liquid damage, misuse, unauthorised repairs, wear & tear, and consumables (gaskets, filters, batteries).",
        patterns=_p(
            r"(?=.*\bwarranty\b)(?=.*\b(?:not\s+cover|does\s+not\s+cover|water\s+damage|liquid|spills?|accidental(?:\s+damage)?|physical\s+damage|dropped|tuta|crack(?:ed)?|consumables?|gasket)\b)",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="warranty_coverage_scope",
        section_ids=("3.2",),
        title="What warranty covers",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Covers manufacturing defects under normal household use (repair or replace).",
        patterns=_p(
            r"(?=.*\bwarranty\b)(?=.*\b(?:what\s+(?:is|does).*cover|covered\s+(?:by|under)|covers\s+what|manufacturing\s+defects?)\b)",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="warranty_eligibility_and_duration",
        section_ids=("3.1",),
        title="Which products carry a brand warranty",
        product_dependent=True,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Brand warranty applies only if catalogue entry lists warranty_months; absent warranty_months means no brand warranty (30-day return still applies).",
        patterns=_p(
            r"\b(?:which\s+products\s+carry\s+(?:a\s+)?warranty|warranty\s+policy|brand\s+warranty\s+policy)\b",
            r"^\s*(?:any\s+)?warranty\s*(?:available|hai|hoga)?\s*\??$",
        ),
        priority=16,
    ),
    # Section 1: Returns, Exchanges, Refunds, Damaged Items
    PolicyTopicEntry(
        topic_id="damaged_defective_or_wrong_item",
        section_ids=("1.7",),
        title="Damaged, defective or wrong items",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Raise return within 30 days for replacement (subject to stock) or full refund; photos may be requested.",
        patterns=_p(
            r"(?:\b(?:damaged|defective|dented|cracked|scratched|leaking|malfunctioning|wrong\s+item|galat\s+item|tuta\s+hua|missing\s+part)\b"
            r"|(?<!seal )(?<!seal is )\bbroken\s+item\b"
            r"|\b(?:arrived|came|received|delivered|mila|aaya|aayi)\s+(?:broken|cracked|dented|scratched|damaged|defective|bent|torn|wrong)\b)",
        ),
        priority=29,
    ),
    PolicyTopicEntry(
        topic_id="size_or_colour_exchange",
        section_ids=("1.6",),
        title="Apparel and footwear exchanges",
        product_dependent=True,
        applicable_categories=("Apparel", "Footwear"),
        applicable_sub_categories=(),
        condition_notes="Apparel and footwear exchangeable for different size/colour of same product within 30 days (or full refund if out of stock).",
        patterns=_p(
            r"\b(?:exchange|size\s+chota|size\s+bada|different\s+size|different\s+colour|size\s+change|badal\s+sakte)\b",
            r"(?=.*\b(?:swap|exchange|replace)\b)(?=.*\b(?:size|larger|smaller|bigger|colou?r)\b)",
        ),
        priority=24,
    ),
    PolicyTopicEntry(
        topic_id="free_returns_no_restocking_fee",
        section_ids=("1.2",),
        title="Free returns and no restocking fee",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Free doorstep pickup; no restocking fee.",
        patterns=_p(
            r"\b(?:restocking\s+fees?|return\s+charges?|return\s+fees?|pickup\s+charges?|free\s+returns?|return\s+shipping\s+cost)\b",
            r"(?=.*\b(?:return|returning|wapas)\b)(?=.*\b(?:extra\s+(?:fee|charge)s?|fees?|cost|charges?|deduct(?:ed)?)\b)",
        ),
        priority=24,
    ),
    PolicyTopicEntry(
        topic_id="returned_item_condition",
        section_ids=("1.3",),
        title="Condition of returned items",
        product_dependent=True,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Unused, unwashed, original tags/labels/packaging/free gifts; footwear requires original shoebox.",
        patterns=_p(
            r"(?=.*\b(?:return|returns|returning|returned|wapas)\b)(?=.*\b(?:condition|tags?|washed|unwashed|shoebox|original\s+box|packaging|worn|free\s+gift)\b)",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="how_to_start_return",
        section_ids=("1.4",),
        title="How to start a return",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Start from My Orders; pickup usually scheduled within 2 business days.",
        patterns=_p(
            r"\b(?:how\s+to|where\s+(?:do\s+i|can\s+i|to))\s+(?:start|initiate|raise|request|file)\s+(?:a\s+)?return\b|\b(?:return\s+kaise\s+kare|return\s+process)\b",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="refund_processing_timeline",
        section_ids=("1.5",),
        title="Refund timeline and COD refund method",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Initiated within 2 business days of pickup QC; prepaid 5-7 business days; COD via bank/UPI or store credit.",
        patterns=_p(
            r"(?!.*\b(?:failed\s+(?:order|payment)|payment\s+failed|payment\s+kat\s+gaya|pais[ae]\s+kat\s+gaya|confirm\s+nahi|money\s+(?:was\s+)?deducted|amount\s+deducted|debited|unplaced)\b)"
            r"\b(?:refund|paisa\s+wapas|money\s+back|store\s+credit|cod\s+refund)\b",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="sale_and_discounted_item_policy",
        section_ids=("7.5", "1.1"),
        title="Sale and discounted items return/warranty parity",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Sale/discounted items carry the exact same return policy (Section 1) and warranty (Section 3) as full-price items.",
        patterns=_p(
            r"(?=.*\b(?:sale|discounted)\b)(?=.*\b(?:return|warranty|exchange|refund)\b)",
        ),
        priority=24,
    ),
    PolicyTopicEntry(
        topic_id="return_window",
        section_ids=("1.1",),
        title="30-day return window",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Most products returnable within 30 days of delivery; exceptions in Section 6.",
        patterns=_p(
            r"\b(?:return\s+window|return\s+policy|return\s+days|return\s+period|(?:how\s+many\s+days|how\s+long|within\s+how\s+many\s+days).*return|kitne\s+din.*(?:return|wapas))\b",
        ),
        priority=19,
    ),
    PolicyTopicEntry(
        topic_id="return_eligibility",
        section_ids=("1.1",),
        title="Product return eligibility",
        product_dependent=True,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Most products are eligible for return within 30 days unless restricted by Section 6 hygiene rules.",
        patterns=_p(
            r"(?:\b(?:can\s+i\s+return|can\s+we\s+return|returnable|return\s+possible|eligible\s+for\s+return|return\s+allowed)\b"
            r"|^\s*(?:returns?|return\s+possible|wapas)\s*\??$"
            r"|(?=.*\b(?:return|wapas)\b)(?=.*\b(?:kar\s+sakt[aei]|ho\s+sakt[aei]|ho\s+jayeg[ai]|hog[ai])\b))",
        ),
        priority=17,
    ),
    # Section 2: Shipping & Delivery
    PolicyTopicEntry(
        topic_id="free_delivery",
        section_ids=("2.1",),
        title="₹499 free delivery threshold",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Free delivery on orders >= ₹499.",
        patterns=_p(
            r"\b(?:free\s+delivery|free\s+shipping|(?:shipping|delivery)\s+(?:is\s+)?free)\b",
            r"(?=.*\b(?:shipping|delivery|deliver)\b)(?=.*\b(?:free|499|order\s+worth|cart\s+worth|minimum\s+order)\b)",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="shipping_charges",
        section_ids=("2.1",),
        title="Delivery and shipping charges",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="₹49 delivery charge on orders below ₹499; free on orders >= ₹499.",
        patterns=_p(
            r"\b(?:delivery\s+charges?|delivery\s+fees?|delivery\s+cost|shipping\s+charges?|shipping\s+fees?|shipping\s+cost|delivery\s+kitna\s+lagta|shipping\s+kitna)\b",
            r"(?!.*\b(?:cash\s+on\s+delivery|cod)\b)(?=.*\b(?:delivery|shipping)\b)(?=.*\b(?:charges?|fees?|cost)\b)",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="delivery_timelines",
        section_ids=("2.2",),
        title="Delivery timelines (metro vs other locations)",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Metro cities: 2-4 business days; other locations: 4-7 business days.",
        patterns=_p(
            r"\b(?:delivery\s+time(?:line)?s?|shipping\s+time|delivery\s+speed|how\s+(?:long|fast|many\s+days).*(?:deliver|delivery|shipping|reach)|kitne\s+din\s+(?:m(?:e|ein)\s+(?:deliver|aayega)|lagenge|lagte|lagta))\b",
            r"(?=.*\b(?:pin\s*codes?|pincodes?)\b)(?=.*\b(?:kitne\s+din|how\s+many\s+days|when|kab|deliver|delivery|shipping|reach)\b)",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="delivery_locations_international",
        section_ids=("2.3",),
        title="Where we deliver (India only)",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Deliver only within India to serviceable PIN codes; no international shipping.",
        patterns=_p(
            r"\b(?:international\s+(?:shipping|delivery)|(?:ship|deliver)\s+(?:across|all\s+over|everywhere\s+in|anywhere\s+in)\s+india|ship\s+outside\s+india|deliver\s+outside\s+india|deliver\s+to\s+(?:usa|uk|dubai|abroad)|serviceable\s+pin\s*codes?)\b",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="order_tracking_policy",
        section_ids=("2.4",),
        title="Order tracking link policy",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Tracking link sent via SMS and email once dispatched.",
        patterns=_p(
            r"\b(?:how\s+to\s+track|tracking\s+link|order\s+tracking)\b",
        ),
        priority=20,
    ),
    PolicyTopicEntry(
        topic_id="stock_status_and_preorders",
        section_ids=("2.5",),
        title="Out-of-stock and pre-order policy",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Out-of-stock items cannot be ordered; no pre-orders or back-orders; low stock means few units left.",
        patterns=_p(
            r"\b(?:pre[\s\-]?orders?|back[\s\-]?orders?|can\s+i\s+order\s+out\s+of\s+stock)\b",
            r"(?=.*\blow\s+stock\b)(?=.*\b(?:mean|means|meaning|what|kya|explain)\b)",
        ),
        priority=23,
    ),
    # Section 4: Payments & COD
    PolicyTopicEntry(
        topic_id="accepted_payment_methods",
        section_ids=("4.1",),
        title="Accepted payment methods",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="UPI, credit/debit cards, net banking, mobile wallets, and COD.",
        patterns=_p(
            r"\b(?:payment\s+methods?|payment\s+options?|how\s+can\s+i\s+pay|upi\s+accepted|accept\s+credit\s+cards?)\b",
        ),
        priority=22,
    ),
    PolicyTopicEntry(
        topic_id="cash_on_delivery_rules",
        section_ids=("4.2",),
        title="Cash on Delivery (COD) limit and fee",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="COD available up to ₹10,000 at serviceable PIN codes with no extra fee; payable by cash or UPI.",
        patterns=_p(
            r"(?!.*\b(?:refund|paisa\s+wapas|money\s+back)\b)\b(?:cod|cash\s+on\s+delivery)\b",
        ),
        priority=26,
    ),
    PolicyTopicEntry(
        topic_id="failed_payment_reversal",
        section_ids=("4.3",),
        title="Failed payments and automatic reversal",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Debited amount for unplaced order is automatically reversed within 5-7 business days.",
        patterns=_p(
            r"\b(?:money\s+debited|payment\s+failed|failed\s+payment|failed\s+order|pais[ae]\s+kat\s+gaya|payment\s+kat\s+gaya|amount\s+deducted|money\s+(?:was\s+)?deducted)\b",
            r"(?=.*\b(?:deducted|debited|kat\s+gaya)\b)(?=.*\b(?:order|confirm\s+nahi|unplaced|failed|upi|refund)\b)",
        ),
        priority=28,
    ),
    # Section 7: Prices & Offers
    PolicyTopicEntry(
        topic_id="tax_gst_inclusion",
        section_ids=("7.1",),
        title="Selling price GST inclusion and MRP discount",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Selling price is inclusive of GST; discount = MRP - selling price.",
        patterns=_p(
            r"\b(?:gst|inclusive\s+of\s+tax|extra\s+tax|tax\s+included)\b",
        ),
        priority=25,
    ),
    PolicyTopicEntry(
        topic_id="price_changes_and_snapshot",
        section_ids=("7.2",),
        title="Price changes and catalogue snapshot date",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Price at order placement applies; catalogue snapshot effective 1 October 2026.",
        patterns=_p(
            r"\b(?:price\s+change|snapshot\s+date|prices?\s+current\s+as\s+of)\b",
        ),
        priority=22,
    ),
    PolicyTopicEntry(
        topic_id="coupons_policy",
        section_ids=("7.3",),
        title="Coupon usage and combination rules",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="One coupon per order; cannot combine coupons or apply to delivery charges.",
        patterns=_p(
            r"\b(?:coupons?|promo\s+codes?|discount\s+codes?|voucher\s+codes?|combine\s+(?:coupons?|codes?))\b",
        ),
        priority=28,
    ),
    PolicyTopicEntry(
        topic_id="no_price_matching",
        section_ids=("7.4",),
        title="No external price matching",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Saffron Retail does not match prices from other websites or stores.",
        patterns=_p(
            r"\b(?:price\s+match(?:ing)?|match\s+(?:\w+\s+)?prices?)\b",
        ),
        priority=26,
    ),
    # Section 8: Customer Support
    PolicyTopicEntry(
        topic_id="customer_support_contact",
        section_ids=("8.1",),
        title="Customer support contact channels and hours",
        product_dependent=False,
        applicable_categories=(),
        applicable_sub_categories=(),
        condition_notes="Chat, support@saffronretail.example, +91-90000-12345, 9 AM to 9 PM IST all days.",
        patterns=_p(
            r"\b(?:customer\s+support|customer\s+care|support\s+email|helpline|support\s+phone|support\s+hours|contact\s+number)\b",
            r"\b(?:contact|reach)\s+(?:saffron(?:\s+retail)?\s+)?(?:customer\s+)?(?:support|care)\b",
            r"(?=.*\b(?:support|care|helpline)\b)(?=.*\b(?:phone\s+number|email|contact|hours|call)\b)",
        ),
        priority=28,
    ),
)

POLICY_GAP_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:loyalty\s+(?:points?|coins?|program|rewards?)|reward\s+(?:points?|coins?)|saffron\s+(?:loyalty\s+)?coins?|coins?\s+kaise|membership\s+tier|vip\s+club)\b", re.IGNORECASE), "loyalty_or_rewards_program"),
    (re.compile(r"\b(?:emi|no[\s\-]?cost\s+emi|installments?|instalments?|bnpl|pay\s+later)\b", re.IGNORECASE), "emi_or_installment_financing"),
    (re.compile(r"\b(?:gift\s+wrap(?:ping)?|gift\s+cards?|gift\s+vouchers?|gift\s+pack\s+karke)\b", re.IGNORECASE), "gift_wrapping_or_gift_cards"),
    (re.compile(r"\b(?:wholesale|bulk\s+order|corporate\s+discount|b2b\s+order|gst\s+business\s+invoice)\b", re.IGNORECASE), "b2b_or_bulk_orders"),
    (re.compile(r"\b(?:alteration|tailoring|stitching\s+service)\b", re.IGNORECASE), "alteration_service"),
)


class PolicyTopicRegistry:
    """Provides access to all 31 reviewed policy topics covering all 30 official policy subsections."""

    def __init__(self) -> None:
        self._by_id = {t.topic_id: t for t in POLICY_TOPICS}

    @property
    def topics(self) -> tuple[PolicyTopicEntry, ...]:
        return POLICY_TOPICS

    def get(self, topic_id: str) -> PolicyTopicEntry | None:
        return self._by_id.get(topic_id)

    def all_covered_subsections(self) -> list[str]:
        return sorted({sid for t in POLICY_TOPICS for sid in t.section_ids})

    def stats(self) -> dict[str, int]:
        return {
            "total_topics": len(POLICY_TOPICS),
            "covered_subsections": len(self.all_covered_subsections()),
            "product_dependent_topics": sum(1 for t in POLICY_TOPICS if t.product_dependent),
            "policy_gap_detectors": len(POLICY_GAP_PATTERNS),
        }
