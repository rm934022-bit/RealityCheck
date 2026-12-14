"""Transactional, repeatable dataset preparation and atomic SQLite build pipeline."""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.exceptions import DatasetValidationError
from app.database.connection import open_sqlite_connection
from app.database.schema import create_indexes, initialize_schema
from app.schemas.catalogue import (
    CatalogueProduct,
    classify_attribute_value,
    detect_python_value_type,
)
from app.schemas.policy import PolicyDocument
from app.services.catalogue_loader import (
    CatalogueLoader,
    EquivalenceReport,
    compute_file_sha256,
    extract_product_line,
)
from app.services.catalogue_validator import CatalogueValidationReport, CatalogueValidator
from app.services.dataset_profiler import DatasetProfiler
from app.services.policy_loader import PolicyLoader
from app.services.question_loader import QuestionLoader

REQUIRED_DATASET_FILES: tuple[str, ...] = (
    "catalogue.csv",
    "catalogue.jsonl",
    "policy.md",
    "questions_dev.csv",
    "questions_test.csv",
)


@dataclass
class PreparationSummary:
    """Result returned by a completed data preparation run."""

    db_path: Path
    product_count: int
    attribute_row_count: int
    attribute_item_row_count: int
    policy_parent_count: int
    policy_subsection_count: int
    dev_question_count: int
    test_question_count: int
    csv_jsonl_equivalent: bool
    checksums: dict[str, str]
    reports_written: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "db_path": str(self.db_path),
            "product_count": self.product_count,
            "attribute_row_count": self.attribute_row_count,
            "attribute_item_row_count": self.attribute_item_row_count,
            "policy_parent_count": self.policy_parent_count,
            "policy_subsection_count": self.policy_subsection_count,
            "dev_question_count": self.dev_question_count,
            "test_question_count": self.test_question_count,
            "csv_jsonl_equivalent": self.csv_jsonl_equivalent,
            "checksums": self.checksums,
            "reports_written": self.reports_written,
        }


class DataPreparationPipeline:
    """Orchestrates validation, atomic SQLite creation, integrity checks, and dataset profiling."""

    def __init__(
        self,
        *,
        data_dir: Path,
        db_path: Path,
        reports_dir: Path,
        require_csv_jsonl_equivalence: bool = True,
    ) -> None:
        self._data_dir = data_dir.resolve()
        self._db_path = db_path.resolve()
        self._reports_dir = reports_dir.resolve()
        self._require_equivalence = require_csv_jsonl_equivalence

        self._catalogue_loader = CatalogueLoader()
        self._catalogue_validator = CatalogueValidator()
        self._policy_loader = PolicyLoader()
        self._question_loader = QuestionLoader()
        self._profiler = DatasetProfiler()

    def run(self) -> PreparationSummary:
        # 1 & 2. Locate official dataset and validate required files
        if not self._data_dir.is_dir():
            raise DatasetValidationError(
                f"Dataset directory does not exist: {self._data_dir}",
                details={"data_dir": str(self._data_dir)},
            )

        missing_files = [
            fname for fname in REQUIRED_DATASET_FILES if not (self._data_dir / fname).is_file()
        ]
        if missing_files:
            raise DatasetValidationError(
                f"Missing required official dataset files: {missing_files}",
                details={"missing_files": missing_files, "data_dir": str(self._data_dir)},
            )

        # 3. Compute source checksums (note: truth file checksum recorded if present, never loaded into DB)
        checksums: dict[str, str] = {}
        for fname in REQUIRED_DATASET_FILES:
            checksums[fname] = compute_file_sha256(self._data_dir / fname)
        optional_truth = self._data_dir / "questions_dev_truth.jsonl"
        if optional_truth.is_file():
            checksums["questions_dev_truth.jsonl"] = compute_file_sha256(optional_truth)

        # 4. Load and validate catalogue records (authoritative CSV + JSONL)
        csv_products = self._catalogue_loader.load_csv(self._data_dir / "catalogue.csv")
        jsonl_products = self._catalogue_loader.load_jsonl(self._data_dir / "catalogue.jsonl")
        validation_report: CatalogueValidationReport = self._catalogue_validator.validate(csv_products)
        if not validation_report.is_valid:
            raise DatasetValidationError(
                "Catalogue validation failed.",
                details={"errors": validation_report.errors},
            )

        # 5. Compare CSV and JSONL representations
        equivalence_report: EquivalenceReport = self._catalogue_loader.compare_csv_and_jsonl(
            csv_products, jsonl_products
        )
        if self._require_equivalence and not equivalence_report.is_equivalent:
            raise DatasetValidationError(
                "catalogue.csv and catalogue.jsonl are not equivalent.",
                details=equivalence_report.to_dict(),
            )

        # 6. Parse policy document
        policy_doc: PolicyDocument = self._policy_loader.load(self._data_dir / "policy.md")

        # 7. Validate development and test question files (production loader, isolated from truth)
        dev_questions = self._question_loader.load_csv(self._data_dir / "questions_dev.csv")
        dev_threads = self._question_loader.group_conversations(dev_questions)
        test_questions = self._question_loader.load_csv(self._data_dir / "questions_test.csv")
        test_threads = self._question_loader.group_conversations(test_questions)

        # 8–12. Build SQLite database safely in an isolated staging file, verify integrity, then atomic swap
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        staging_path = self._db_path.with_name(f"{self._db_path.name}.staging.{os.getpid()}.tmp")
        if staging_path.exists():
            staging_path.unlink()

        imported_at_utc = datetime.now(timezone.utc).isoformat()
        try:
            attr_rows, attr_item_rows = self._populate_staging_database(
                staging_path=staging_path,
                products=csv_products,
                policy_doc=policy_doc,
                checksums=checksums,
                imported_at_utc=imported_at_utc,
                dev_question_count=len(dev_questions),
                test_question_count=len(test_questions),
            )
            self._verify_database_integrity(
                staging_path=staging_path,
                expected_products=len(csv_products),
                expected_attr_rows=attr_rows,
                expected_attr_items=attr_item_rows,
                expected_policies=len(policy_doc.sections),
            )
            os.replace(staging_path, self._db_path)
        except Exception:
            if staging_path.exists():
                staging_path.unlink()
            raise

        # 13. Generate profiling and validation reports
        self._reports_dir.mkdir(parents=True, exist_ok=True)
        profile = self._profiler.build_profile(
            products=csv_products,
            validation_report=validation_report,
            equivalence_report=equivalence_report,
            policy_doc=policy_doc,
            dev_questions=dev_questions,
            dev_threads=dev_threads,
            test_questions=test_questions,
            test_threads=test_threads,
            checksums=checksums,
        )

        profile_json_path = self._reports_dir / "dataset_profile.json"
        profile_md_path = self._reports_dir / "dataset_profile.md"
        validation_json_path = self._reports_dir / "catalogue_validation_report.json"
        equivalence_json_path = self._reports_dir / "catalogue_equivalence_report.json"

        self._profiler.save_reports(profile, profile_json_path, profile_md_path)
        validation_json_path.write_text(
            json.dumps(validation_report.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        equivalence_json_path.write_text(
            json.dumps(equivalence_report.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        return PreparationSummary(
            db_path=self._db_path,
            product_count=len(csv_products),
            attribute_row_count=attr_rows,
            attribute_item_row_count=attr_item_rows,
            policy_parent_count=policy_doc.parent_section_count,
            policy_subsection_count=policy_doc.subsection_count,
            dev_question_count=len(dev_questions),
            test_question_count=len(test_questions),
            csv_jsonl_equivalent=equivalence_report.is_equivalent,
            checksums=checksums,
            reports_written={
                "dataset_profile_json": str(profile_json_path),
                "dataset_profile_markdown": str(profile_md_path),
                "catalogue_validation_json": str(validation_json_path),
                "catalogue_equivalence_json": str(equivalence_json_path),
            },
        )

    def _populate_staging_database(
        self,
        *,
        staging_path: Path,
        products: list[CatalogueProduct],
        policy_doc: PolicyDocument,
        checksums: dict[str, str],
        imported_at_utc: str,
        dev_question_count: int,
        test_question_count: int,
    ) -> tuple[int, int]:
        conn = open_sqlite_connection(staging_path, readonly=False)
        try:
            initialize_schema(conn)

            product_tuples: list[tuple[Any, ...]] = []
            attr_tuples: list[tuple[Any, ...]] = []
            attr_item_tuples: list[tuple[Any, ...]] = []

            for p in products:
                full_line, base_line = extract_product_line(p.brand, p.title)
                product_tuples.append(
                    (
                        p.product_id,
                        p.title,
                        p.title.strip().lower(),
                        p.brand,
                        p.brand.strip().lower(),
                        full_line,
                        full_line.lower() if full_line else None,
                        base_line,
                        base_line.lower() if base_line else None,
                        p.category,
                        p.category.strip().lower(),
                        p.sub_category,
                        p.sub_category.strip().lower(),
                        p.description,
                        json.dumps(p.attributes, ensure_ascii=False),
                        p.price_inr,
                        p.mrp_inr,
                        p.discount_inr,
                        p.stock_status.value,
                        p.rating,
                        p.review_count,
                    )
                )

                for ak, av in p.attributes.items():
                    vtype = detect_python_value_type(av)
                    vstate = classify_attribute_value(present=True, value=av).value

                    str_val: str | None = None
                    str_lower: str | None = None
                    int_val: int | None = None
                    float_val: float | None = None
                    bool_val: int | None = None

                    if vtype == "str":
                        str_val = av
                        str_lower = av.strip().lower()
                    elif vtype == "bool":
                        bool_val = 1 if av else 0
                    elif vtype == "int":
                        int_val = int(av)
                        float_val = float(av)
                    elif vtype == "float":
                        float_val = float(av)
                    elif vtype == "list":
                        for idx, elem in enumerate(av):
                            etype = detect_python_value_type(elem)
                            e_str = elem if etype == "str" else None
                            e_str_low = elem.strip().lower() if etype == "str" else None
                            e_num = float(elem) if etype in ("int", "float") else None
                            e_bool = (1 if elem else 0) if etype == "bool" else None
                            attr_item_tuples.append(
                                (p.product_id, ak, idx, etype, e_str, e_str_low, e_num, e_bool)
                            )

                    attr_tuples.append(
                        (
                            p.product_id,
                            ak,
                            vtype,
                            vstate,
                            str_val,
                            str_lower,
                            int_val,
                            float_val,
                            bool_val,
                            json.dumps(av, ensure_ascii=False),
                        )
                    )

            conn.executemany(
                """
                INSERT INTO products (
                    product_id, title, title_lower, brand, brand_lower,
                    product_line, product_line_lower, base_product_line, base_product_line_lower,
                    category, category_lower, sub_category, sub_category_lower,
                    description, attributes_json, price_inr, mrp_inr, discount_inr,
                    stock_status, rating, review_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                product_tuples,
            )

            conn.executemany(
                """
                INSERT INTO product_attributes (
                    product_id, attr_key, value_type, value_state,
                    str_value, str_value_lower, int_value, float_value, bool_value, json_value
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                attr_tuples,
            )

            conn.executemany(
                """
                INSERT INTO product_attribute_items (
                    product_id, attr_key, item_index, item_type,
                    str_value, str_value_lower, num_value, bool_value
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                attr_item_tuples,
            )

            # Insert parent policy sections first, then subsections so foreign keys succeed
            ordered_policy = [s for s in policy_doc.sections if s.is_parent] + [
                s for s in policy_doc.sections if not s.is_parent
            ]
            conn.executemany(
                """
                INSERT INTO policy_sections (
                    section_id, parent_section_id, is_parent, title, heading_markdown,
                    body_text, full_markdown, referenced_sections_json,
                    mentioned_rupee_amounts_json, policy_version, source_file, display_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        s.section_id,
                        s.parent_section_id,
                        1 if s.is_parent else 0,
                        s.title,
                        s.heading_markdown,
                        s.body_text,
                        s.full_markdown,
                        json.dumps(s.referenced_sections, ensure_ascii=False),
                        json.dumps(s.mentioned_rupee_amounts, ensure_ascii=False),
                        s.policy_version,
                        s.source_file,
                        s.display_order,
                    )
                    for s in ordered_policy
                ],
            )

            metadata_entries: dict[str, str] = {
                "imported_at_utc": imported_at_utc,
                "authoritative_catalogue_source": "catalogue.csv",
                "product_count": str(len(products)),
                "attribute_row_count": str(len(attr_tuples)),
                "attribute_item_row_count": str(len(attr_item_tuples)),
                "policy_version": policy_doc.policy_version,
                "policy_parent_section_count": str(policy_doc.parent_section_count),
                "policy_subsection_count": str(policy_doc.subsection_count),
                "dev_question_count": str(dev_question_count),
                "test_question_count": str(test_question_count),
                "sha256_catalogue_csv": checksums["catalogue.csv"],
                "sha256_catalogue_jsonl": checksums["catalogue.jsonl"],
                "sha256_policy_md": checksums["policy.md"],
                "sha256_questions_dev_csv": checksums["questions_dev.csv"],
                "sha256_questions_test_csv": checksums["questions_test.csv"],
            }
            conn.executemany(
                "INSERT INTO dataset_metadata (meta_key, meta_value, updated_at_utc) VALUES (?, ?, ?)",
                [(k, v, imported_at_utc) for k, v in sorted(metadata_entries.items())],
            )

            create_indexes(conn)
            conn.commit()
            return len(attr_tuples), len(attr_item_tuples)
        finally:
            conn.close()

    def _verify_database_integrity(
        self,
        *,
        staging_path: Path,
        expected_products: int,
        expected_attr_rows: int,
        expected_attr_items: int,
        expected_policies: int,
    ) -> None:
        conn = open_sqlite_connection(staging_path, readonly=True)
        try:
            integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
            if integrity != "ok":
                raise DatasetValidationError(
                    f"SQLite integrity_check failed: {integrity}",
                    details={"integrity_check": integrity},
                )

            fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
            if fk_violations:
                raise DatasetValidationError(
                    f"SQLite foreign_key_check detected {len(fk_violations)} violations.",
                    details={"violation_count": len(fk_violations)},
                )

            actual_products = int(conn.execute("SELECT COUNT(*) FROM products").fetchone()[0])
            actual_attrs = int(conn.execute("SELECT COUNT(*) FROM product_attributes").fetchone()[0])
            actual_items = int(conn.execute("SELECT COUNT(*) FROM product_attribute_items").fetchone()[0])
            actual_policies = int(conn.execute("SELECT COUNT(*) FROM policy_sections").fetchone()[0])

            if (
                actual_products != expected_products
                or actual_attrs != expected_attr_rows
                or actual_items != expected_attr_items
                or actual_policies != expected_policies
            ):
                raise DatasetValidationError(
                    "SQLite row counts do not match validated dataset totals.",
                    details={
                        "products": (actual_products, expected_products),
                        "product_attributes": (actual_attrs, expected_attr_rows),
                        "product_attribute_items": (actual_items, expected_attr_items),
                        "policy_sections": (actual_policies, expected_policies),
                    },
                )
        except sqlite3.Error as exc:
            raise DatasetValidationError(
                f"SQLite verification query failed: {exc}",
                details={"error": str(exc)},
            ) from exc
        finally:
            conn.close()
