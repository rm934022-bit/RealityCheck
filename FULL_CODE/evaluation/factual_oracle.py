"""Independent Factual Oracle reading storage/realitycheck.db and data/policy.md directly (Phase 6)."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.verification.price_validator import (
    extract_conversation_budget_numbers,
    extract_free_text_rupee_amounts,
)

_SKU_RE = re.compile(r"\b(SKU-[A-Z0-9]{4,16})\b")
_COMP_DIFF_RE = re.compile(r"\(numeric\s+difference:\s*([0-9][0-9,]*(?:\.[0-9]+)?)\)", re.IGNORECASE)


@dataclass
class OracleAuditResult:
    """Independent oracle verification result for a single assistant response."""

    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    hallucinated_prices: int = 0
    invalid_product_citations: int = 0
    invalid_policy_citations: int = 0
    constraint_violations: int = 0


class IndependentFactualOracle:
    """Audits SubmissionRecord + answer_text directly against SQLite catalogue and policy.md."""

    def __init__(self, *, db_path: Path, policy_md_path: Path) -> None:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            self.products: dict[str, dict[str, Any]] = {}
            for r in conn.execute("SELECT * FROM products"):
                d = dict(r)
                d["attributes"] = json.loads(d["attributes_json"])
                self.products[d["product_id"]] = d

            self.policy_sections: dict[str, dict[str, Any]] = {}
            self.policy_rupee_amounts: set[float] = set()
            for r in conn.execute("SELECT * FROM policy_sections"):
                d = dict(r)
                self.policy_sections[d["section_id"]] = d
                for amt in json.loads(d["mentioned_rupee_amounts_json"]):
                    self.policy_rupee_amounts.add(float(amt))
        finally:
            conn.close()
        self.policy_raw_text = policy_md_path.read_text(encoding="utf-8")

    def audit(
        self,
        *,
        record: dict[str, Any],
        expected: dict[str, Any] | None = None,
        conversation_queries: list[str] | None = None,
    ) -> OracleAuditResult:
        errors: list[str] = []
        warnings: list[str] = []
        hallucinated_prices = 0
        invalid_pids = 0
        invalid_psecs = 0
        constraint_viols = 0

        action = record.get("action")
        text = (record.get("answer_text") or "").strip()
        cited_pids: list[str] = list(record.get("cited_product_ids") or [])
        cited_secs: list[str] = list(record.get("cited_policy_sections") or [])
        stated_prices: list[dict[str, Any]] = list(record.get("stated_prices") or [])
        stated_facts: list[dict[str, Any]] = list(record.get("stated_facts") or [])

        if action not in ("answer", "clarify", "refuse"):
            errors.append(f"Invalid official action: {action!r}")
        if not text:
            errors.append("Empty answer_text")
        if len(cited_pids) > 10:
            errors.append(f"Cited product count {len(cited_pids)} exceeds official limit 10")

        # 1. Check product citations exist in catalogue
        for pid in cited_pids:
            if pid not in self.products:
                invalid_pids += 1
                errors.append(f"Non-existent cited product_id: {pid}")

        # 2. Check policy citations exist in policy.md
        for sec in cited_secs:
            if sec not in self.policy_sections:
                invalid_psecs += 1
                errors.append(f"Non-existent cited policy section: {sec}")

        # 3. Check SKU tokens in answer_text exist
        for m in _SKU_RE.finditer(text):
            if m.group(1) not in self.products:
                invalid_pids += 1
                errors.append(f"Fake SKU token in answer_text: {m.group(1)}")

        # 4. Check stated_prices against authoritative price_inr
        cited_set = set(cited_pids)
        for sp in stated_prices:
            pid = sp.get("product_id")
            val = sp.get("price_inr")
            if pid not in cited_set or pid not in self.products:
                hallucinated_prices += 1
                errors.append(f"stated_price on uncited/unknown product {pid}: {val}")
            else:
                auth_p = int(self.products[pid]["price_inr"])
                if abs(float(val) - float(auth_p)) > 0.5:
                    hallucinated_prices += 1
                    errors.append(f"stated_price mismatch on {pid}: {val} != {auth_p}")

        # 5. Check stated_facts against authoritative catalogue record
        for sf in stated_facts:
            pid = sf.get("product_id")
            fld = sf.get("field")
            val = sf.get("value")
            if pid not in cited_set or pid not in self.products:
                errors.append(f"stated_fact on uncited/unknown product {pid}.{fld}")
                continue
            prod = self.products[pid]
            if fld == "discount_inr":
                auth_v = int(prod["mrp_inr"]) - int(prod["price_inr"])
            elif fld in prod and fld != "attributes_json":
                auth_v = prod[fld]
            elif fld in prod["attributes"]:
                auth_v = prod["attributes"][fld]
            else:
                errors.append(f"stated_fact field {fld!r} absent on {pid}")
                continue

            if isinstance(auth_v, float) and isinstance(val, (int, float)):
                if abs(float(val) - float(auth_v)) > 0.05:
                    errors.append(f"stated_fact float mismatch {pid}.{fld}: {val} != {auth_v}")
            elif isinstance(auth_v, str) and isinstance(val, str):
                if val.strip().lower() != auth_v.strip().lower():
                    errors.append(f"stated_fact str mismatch {pid}.{fld}: {val!r} != {auth_v!r}")
            elif val != auth_v:
                errors.append(f"stated_fact value mismatch {pid}.{fld}: {val!r} != {auth_v!r}")

        # 6. Check free-text rupee tokens in answer_text
        allowed_rupee: set[float] = extract_conversation_budget_numbers(conversation_queries or [])
        if cited_secs:
            allowed_rupee |= self.policy_rupee_amounts
        for pid in cited_pids:
            if pid in self.products:
                pr = float(self.products[pid]["price_inr"])
                mrp = float(self.products[pid]["mrp_inr"])
                allowed_rupee |= {pr, mrp, mrp - pr}

        for amt in extract_free_text_rupee_amounts(text):
            if not any(abs(amt - a) <= 0.5 for a in allowed_rupee):
                hallucinated_prices += 1
                errors.append(f"Ungrounded free-text currency amount: ₹{amt}")

        # 7. Check comparison arithmetic if present
        comp_m = _COMP_DIFF_RE.search(text)
        if comp_m and len(cited_pids) >= 2:
            p_a = self.products.get(cited_pids[0])
            p_b = self.products.get(cited_pids[1])
            if p_a and p_b:
                exp_diff = abs(int(p_a["price_inr"]) - int(p_b["price_inr"]))
                got_diff = int(round(float(comp_m.group(1).replace(",", ""))))
                if got_diff != exp_diff:
                    errors.append(f"Comparison difference {got_diff} != {exp_diff}")

        # 8. Expected-case assertions (when provided)
        if expected:
            exp_act = expected.get("action")
            if exp_act and action != exp_act:
                errors.append(f"Action {action!r} != expected {exp_act!r}")

            exp_pids = expected.get("product_ids_any") or []
            if exp_pids and not any(pid in cited_pids for pid in exp_pids):
                errors.append(f"Cited products {cited_pids} missing any of {exp_pids}")

            exp_secs = expected.get("policy_sections_any") or []
            if exp_secs and not any(sec in cited_secs for sec in exp_secs):
                errors.append(f"Cited policy sections {cited_secs} missing any of {exp_secs}")

            for ef in expected.get("stated_facts") or []:
                if ef["field"] == "price_inr":
                    if not any(
                        sp["product_id"] == ef["product_id"] and sp["price_inr"] == ef["value"]
                        for sp in stated_prices
                    ):
                        errors.append(f"Missing expected stated_price {ef}")
                else:
                    if not any(
                        sf["product_id"] == ef["product_id"]
                        and sf["field"] == ef["field"]
                        and sf["value"] == ef["value"]
                        for sf in stated_facts
                    ):
                        errors.append(f"Missing expected stated_fact {ef}")

            constraints = expected.get("constraints") or {}
            if constraints and action == "answer":
                for pid in cited_pids:
                    prod = self.products.get(pid)
                    if not prod:
                        continue
                    if "sub_category" in constraints and prod["sub_category"] != constraints["sub_category"]:
                        constraint_viols += 1
                        errors.append(f"Constraint violation {pid}: sub_category {prod['sub_category']} != {constraints['sub_category']}")
                    if "max_price_inr" in constraints:
                        incl = constraints.get("max_price_inclusive", True)
                        ok = prod["price_inr"] <= constraints["max_price_inr"] if incl else prod["price_inr"] < constraints["max_price_inr"]
                        if not ok:
                            constraint_viols += 1
                            errors.append(f"Constraint violation {pid}: price {prod['price_inr']} exceeds {constraints['max_price_inr']}")
                    if constraints.get("orderable_only") and prod["stock_status"] == "out_of_stock":
                        constraint_viols += 1
                        errors.append(f"Constraint violation {pid}: out_of_stock")
                    if "colour" in constraints and prod["attributes"].get("colour") != constraints["colour"]:
                        constraint_viols += 1
                        errors.append(f"Constraint violation {pid}: colour != {constraints['colour']}")
                    if "material" in constraints and prod["attributes"].get("material") != constraints["material"]:
                        constraint_viols += 1
                        errors.append(f"Constraint violation {pid}: material != {constraints['material']}")

        return OracleAuditResult(
            passed=(len(errors) == 0),
            errors=errors,
            warnings=warnings,
            hallucinated_prices=hallucinated_prices,
            invalid_product_citations=invalid_pids,
            invalid_policy_citations=invalid_psecs,
            constraint_violations=constraint_viols,
        )
