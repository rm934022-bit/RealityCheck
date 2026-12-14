"""Official dataset profiler generating machine-readable JSON and Markdown reports."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.schemas.catalogue import CatalogueProduct, classify_attribute_value, detect_python_value_type
from app.schemas.policy import PolicyDocument
from app.schemas.questions import ConversationThread, QuestionRecord
from app.services.catalogue_loader import EquivalenceReport, extract_product_line
from app.services.catalogue_validator import CatalogueValidationReport


def _numeric_distribution(values: list[float | int]) -> dict[str, float | int]:
    if not values:
        return {"count": 0}
    arr = np.array(values, dtype=float)
    return {
        "count": int(arr.size),
        "min": round(float(arr.min()), 2),
        "p10": round(float(np.percentile(arr, 10)), 2),
        "p25": round(float(np.percentile(arr, 25)), 2),
        "median_p50": round(float(np.percentile(arr, 50)), 2),
        "mean": round(float(arr.mean()), 2),
        "p75": round(float(np.percentile(arr, 75)), 2),
        "p90": round(float(np.percentile(arr, 90)), 2),
        "p95": round(float(np.percentile(arr, 95)), 2),
        "max": round(float(arr.max()), 2),
        "std": round(float(arr.std()), 2),
    }


class DatasetProfiler:
    """Computes actual, unfabricated statistics across catalogue, policy, and question files."""

    def build_profile(
        self,
        *,
        products: list[CatalogueProduct],
        validation_report: CatalogueValidationReport,
        equivalence_report: EquivalenceReport,
        policy_doc: PolicyDocument,
        dev_questions: list[QuestionRecord],
        dev_threads: list[ConversationThread],
        test_questions: list[QuestionRecord],
        test_threads: list[ConversationThread],
        checksums: dict[str, str],
    ) -> dict[str, Any]:
        category_counts = Counter(p.category for p in products)
        sub_category_counts = Counter(p.sub_category for p in products)
        brand_counts = Counter(p.brand for p in products)
        stock_counts = Counter(p.stock_status.value for p in products)

        prices = [p.price_inr for p in products]
        mrps = [p.mrp_inr for p in products]
        discounts_inr = [p.discount_inr for p in products]
        discount_pcts = [
            round((p.discount_inr / p.mrp_inr) * 100.0, 2) if p.mrp_inr > 0 else 0.0
            for p in products
        ]
        discounted_count = sum(1 for p in products if p.discount_inr > 0)
        full_price_count = sum(1 for p in products if p.discount_inr == 0)

        present_ratings = [p.rating for p in products if p.rating is not None]
        missing_ratings = sum(1 for p in products if p.rating is None)

        attr_key_freq: Counter[str] = Counter()
        attr_key_types: dict[str, Counter[str]] = defaultdict(Counter)
        attr_value_type_totals: Counter[str] = Counter()
        attr_state_totals: Counter[str] = Counter()

        # Product variant groups identified by (brand, product_line, sub_category)
        variant_groups: dict[tuple[str, str, str], list[CatalogueProduct]] = defaultdict(list)
        identifiable_line_count = 0

        for p in products:
            full_line, _ = extract_product_line(p.brand, p.title)
            if full_line:
                identifiable_line_count += 1
                variant_groups[(p.brand, full_line, p.sub_category)].append(p)

            for ak, av in p.attributes.items():
                attr_key_freq[ak] += 1
                vtype = detect_python_value_type(av)
                vstate = classify_attribute_value(present=True, value=av).value
                attr_key_types[ak][vtype] += 1
                attr_value_type_totals[vtype] += 1
                attr_state_totals[vstate] += 1

        multi_variant_groups = [
            {
                "brand": brand,
                "product_line": line,
                "sub_category": sub_cat,
                "variant_count": len(items),
                "distinct_prices": len({i.price_inr for i in items}),
                "distinct_stock_statuses": len({i.stock_status.value for i in items}),
                "product_ids": [i.product_id for i in items],
            }
            for (brand, line, sub_cat), items in sorted(
                variant_groups.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1])
            )
            if len(items) > 1
        ]

        dev_multi = [t for t in dev_threads if len(t.turns) > 1]
        test_multi = [t for t in test_threads if len(t.turns) > 1]

        return {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "source_checksums_sha256": checksums,
            "catalogue": {
                "total_products": len(products),
                "unique_product_ids": validation_report.unique_product_ids,
                "csv_jsonl_equivalent": equivalence_report.is_equivalent,
                "csv_jsonl_difference_count": len(equivalence_report.differences),
                "category_count": len(category_counts),
                "categories": dict(sorted(category_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
                "sub_category_count": len(sub_category_counts),
                "sub_categories": dict(sorted(sub_category_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
                "brand_count": len(brand_counts),
                "brands": dict(sorted(brand_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
                "selling_price_inr_distribution": _numeric_distribution(prices),
                "mrp_inr_distribution": _numeric_distribution(mrps),
                "discount_inr_distribution": {
                    **_numeric_distribution(discounts_inr),
                    "discounted_product_count": discounted_count,
                    "zero_discount_product_count": full_price_count,
                    "discount_percent_distribution": _numeric_distribution(discount_pcts),
                },
                "stock_status_distribution": dict(sorted(stock_counts.items())),
                "ratings": {
                    "rated_product_count": len(present_ratings),
                    "missing_rating_count": missing_ratings,
                    "zero_review_product_count": validation_report.zero_review_count,
                    "distribution": _numeric_distribution(present_ratings),
                },
                "attributes": {
                    "distinct_attribute_keys": len(attr_key_freq),
                    "total_attribute_entries": sum(attr_key_freq.values()),
                    "value_type_counts": dict(sorted(attr_value_type_totals.items())),
                    "value_state_counts": dict(sorted(attr_state_totals.items())),
                    "missing_slots_across_all_keys": validation_report.missing_attribute_slots_across_keys,
                    "key_frequencies": dict(sorted(attr_key_freq.items(), key=lambda kv: (-kv[1], kv[0]))),
                    "key_value_types": {
                        k: dict(sorted(attr_key_types[k].items()))
                        for k, _ in sorted(attr_key_freq.items(), key=lambda kv: (-kv[1], kv[0]))
                    },
                },
                "duplicate_titles": {
                    "group_count": validation_report.duplicate_title_group_count,
                    "product_count_in_groups": validation_report.duplicate_title_product_count,
                    "groups": validation_report.duplicate_title_groups,
                },
                "product_variant_groups": {
                    "products_with_identifiable_line": identifiable_line_count,
                    "total_distinct_brand_line_subcat_groups": len(variant_groups),
                    "multi_variant_group_count": len(multi_variant_groups),
                    "products_in_multi_variant_groups": sum(g["variant_count"] for g in multi_variant_groups),
                    "groups_with_varying_price": sum(1 for g in multi_variant_groups if g["distinct_prices"] > 1),
                    "groups_with_varying_stock": sum(
                        1 for g in multi_variant_groups if g["distinct_stock_statuses"] > 1
                    ),
                    "top_25_largest_variant_groups": multi_variant_groups[:25],
                },
            },
            "policy": {
                "document_title": policy_doc.document_title,
                "policy_version": policy_doc.policy_version,
                "source_file": policy_doc.source_file,
                "total_sections": len(policy_doc.sections),
                "parent_section_count": policy_doc.parent_section_count,
                "subsection_count": policy_doc.subsection_count,
                "parent_sections": [
                    {"section_id": s.section_id, "title": s.title}
                    for s in policy_doc.sections
                    if s.is_parent
                ],
                "subsection_ids": [s.section_id for s in policy_doc.sections if not s.is_parent],
            },
            "questions": {
                "development": {
                    "question_count": len(dev_questions),
                    "conversation_count": len(dev_threads),
                    "single_turn_conversation_count": len(dev_threads) - len(dev_multi),
                    "multi_turn_conversation_count": len(dev_multi),
                    "turns_in_multi_turn_conversations": sum(len(t.turns) for t in dev_multi),
                    "turn_length_distribution": dict(
                        sorted(Counter(len(t.turns) for t in dev_threads).items())
                    ),
                },
                "test": {
                    "question_count": len(test_questions),
                    "conversation_count": len(test_threads),
                    "single_turn_conversation_count": len(test_threads) - len(test_multi),
                    "multi_turn_conversation_count": len(test_multi),
                    "turns_in_multi_turn_conversations": sum(len(t.turns) for t in test_multi),
                    "turn_length_distribution": dict(
                        sorted(Counter(len(t.turns) for t in test_threads).items())
                    ),
                },
            },
        }

    def render_markdown(self, profile: dict[str, Any]) -> str:
        """Render a concise, readable Markdown dataset profiling report."""
        cat = profile["catalogue"]
        pol = profile["policy"]
        qs = profile["questions"]
        sp = cat["selling_price_inr_distribution"]
        mrp = cat["mrp_inr_distribution"]
        disc = cat["discount_inr_distribution"]
        rat = cat["ratings"]
        vg = cat["product_variant_groups"]

        lines: list[str] = [
            "# RealityCheck 2.0 — Official Dataset Profile Report",
            "",
            f"- **Generated (UTC):** `{profile['generated_at_utc']}`",
            "- **Team:** Infinity Matrix",
            "- **Competition:** ZENITH'26 — RT-03 / R3 (Saffron Retail Group)",
            "",
            "## 1. Catalogue Overview",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Total Products (`catalogue.csv`) | **{cat['total_products']:,}** |",
            f"| Unique Product IDs | **{cat['unique_product_ids']:,}** |",
            f"| CSV vs JSONL Exact Equivalence | **`{cat['csv_jsonl_equivalent']}`** ({cat['csv_jsonl_difference_count']} diffs) |",
            f"| Distinct Categories | **{cat['category_count']}** |",
            f"| Distinct Sub-categories | **{cat['sub_category_count']}** |",
            f"| Distinct Brands | **{cat['brand_count']}** |",
            f"| Rated Products | **{rat['rated_product_count']:,}** |",
            f"| Unrated (`rating = null`, `review_count = 0`) | **{rat['missing_rating_count']:,}** |",
            f"| Duplicate Title Groups | **{cat['duplicate_titles']['group_count']}** ({cat['duplicate_titles']['product_count_in_groups']} SKUs) |",
            f"| Multi-Variant Product Line Groups | **{vg['multi_variant_group_count']:,}** ({vg['products_in_multi_variant_groups']:,} SKUs) |",
            "",
            "## 2. Stock Status Distribution",
            "",
            "| Stock Status | Count | Share | Orderable |",
            "|---|---|---|---|",
        ]
        total_p = max(cat["total_products"], 1)
        for status, count in cat["stock_status_distribution"].items():
            orderable = "Yes" if status in ("in_stock", "low_stock") else "No (Policy 2.5)"
            lines.append(f"| `{status}` | {count:,} | {count / total_p * 100:.2f}% | {orderable} |")

        lines.extend(
            [
                "",
                "## 3. Category Distribution",
                "",
                "| Category | Product Count | Share |",
                "|---|---|---|",
            ]
        )
        for cname, ccount in cat["categories"].items():
            lines.append(f"| {cname} | {ccount:,} | {ccount / total_p * 100:.2f}% |")

        lines.extend(
            [
                "",
                "## 4. Top 20 Sub-categories & Brands",
                "",
                "### Top 20 Sub-categories",
                "",
                "| Sub-category | Count |",
                "|---|---|",
            ]
        )
        for sname, scount in list(cat["sub_categories"].items())[:20]:
            lines.append(f"| {sname} | {scount:,} |")

        lines.extend(
            [
                "",
                "### Top 20 Brands (out of 51)",
                "",
                "| Brand | Count |",
                "|---|---|",
            ]
        )
        for bname, bcount in list(cat["brands"].items())[:20]:
            lines.append(f"| {bname} | {bcount:,} |")

        lines.extend(
            [
                "",
                "## 5. Price, MRP, Discount & Rating Distributions",
                "",
                "| Metric | Min | P25 | Median (P50) | Mean | P75 | P95 | Max |",
                "|---|---|---|---|---|---|---|---|",
                f"| Selling Price (`price_inr`, ₹) | {sp['min']:g} | {sp['p25']:g} | {sp['median_p50']:g} | {sp['mean']:.2f} | {sp['p75']:g} | {sp['p95']:g} | {sp['max']:g} |",
                f"| MRP (`mrp_inr`, ₹) | {mrp['min']:g} | {mrp['p25']:g} | {mrp['median_p50']:g} | {mrp['mean']:.2f} | {mrp['p75']:g} | {mrp['p95']:g} | {mrp['max']:g} |",
                f"| Discount (`mrp_inr - price_inr`, ₹) | {disc['min']:g} | {disc['p25']:g} | {disc['median_p50']:g} | {disc['mean']:.2f} | {disc['p75']:g} | {disc['p95']:g} | {disc['max']:g} |",
                f"| Rating (rated items, n={rat['rated_product_count']:,}) | {rat['distribution']['min']:g} | {rat['distribution']['p25']:g} | {rat['distribution']['median_p50']:g} | {rat['distribution']['mean']:.2f} | {rat['distribution']['p75']:g} | {rat['distribution']['p95']:g} | {rat['distribution']['max']:g} |",
                "",
                f"- **Discounted Products (`price_inr < mrp_inr`):** {disc['discounted_product_count']:,}",
                f"- **Full-Price Products (`price_inr == mrp_inr`):** {disc['zero_discount_product_count']:,}",
                "",
                "## 6. Structured Attributes Profile",
                "",
                f"- **Distinct Attribute Keys:** {cat['attributes']['distinct_attribute_keys']}",
                f"- **Total Populated Attribute Key-Value Pairs:** {cat['attributes']['total_attribute_entries']:,}",
                f"- **Value Types:** `{json.dumps(cat['attributes']['value_type_counts'])}`",
                f"- **Value States:** `{json.dumps(cat['attributes']['value_state_counts'])}`",
                "",
                "### Top 25 Most Frequent Attribute Keys",
                "",
                "| Attribute Key | Products With Key | Value Types |",
                "|---|---|---|",
            ]
        )
        for ak, acount in list(cat["attributes"]["key_frequencies"].items())[:25]:
            tmap = ", ".join(f"`{t}`:{n}" for t, n in cat["attributes"]["key_value_types"][ak].items())
            lines.append(f"| `{ak}` | {acount:,} | {tmap} |")

        lines.extend(
            [
                "",
                "## 7. Duplicate Titles & Product Variant Groups",
                "",
                f"- **Duplicate Title Groups:** {cat['duplicate_titles']['group_count']} groups covering {cat['duplicate_titles']['product_count_in_groups']} distinct SKUs (preserved as separate variants, never merged).",
                f"- **Identifiable Product Lines:** {vg['products_with_identifiable_line']:,} / {cat['total_products']:,} products.",
                f"- **Multi-Variant Product Line Groups:** {vg['multi_variant_group_count']:,} groups ({vg['groups_with_varying_price']:,} vary in price, {vg['groups_with_varying_stock']:,} vary in stock status).",
                "",
                "### Sample Duplicate Title Groups",
                "",
                "| Title | SKU Count | Product IDs | Distinguishing Attributes |",
                "|---|---|---|---|",
            ]
        )
        for grp in cat["duplicate_titles"]["groups"][:10]:
            pids = ", ".join(f"`{x}`" for x in grp["product_ids"])
            diffs = ", ".join(f"`{x}`" for x in grp["differing_attributes"]) or "pricing/stock"
            lines.append(f"| {grp['title']} | {grp['count']} | {pids} | {diffs} |")

        lines.extend(
            [
                "",
                "## 8. Store Policy (`policy.md`)",
                "",
                f"- **Document Title:** {pol['document_title']}",
                f"- **Policy Version:** `{pol['policy_version']}`",
                f"- **Parent Sections:** **{pol['parent_section_count']}**",
                f"- **Subsections:** **{pol['subsection_count']}**",
                f"- **Total addressable section records:** **{pol['total_sections']}**",
                "",
                "## 9. Official Question Datasets",
                "",
                "| Split | Questions | Conversations | Single-Turn Convs | Multi-Turn Convs | Turns in Multi-Turn |",
                "|---|---|---|---|---|---|",
                f"| Development (`questions_dev.csv`) | {qs['development']['question_count']} | {qs['development']['conversation_count']} | {qs['development']['single_turn_conversation_count']} | {qs['development']['multi_turn_conversation_count']} | {qs['development']['turns_in_multi_turn_conversations']} |",
                f"| Test (`questions_test.csv`) | {qs['test']['question_count']} | {qs['test']['conversation_count']} | {qs['test']['single_turn_conversation_count']} | {qs['test']['multi_turn_conversation_count']} | {qs['test']['turns_in_multi_turn_conversations']} |",
                "",
            ]
        )
        return "\n".join(lines)

    def save_reports(self, profile: dict[str, Any], json_path: Path, markdown_path: Path) -> None:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        markdown_path.write_text(self.render_markdown(profile), encoding="utf-8")
