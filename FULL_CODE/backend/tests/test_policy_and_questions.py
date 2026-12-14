"""Tests for policy section parsing, question chronological ordering, and conversation/truth isolation."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.exceptions import DatasetValidationError
from app.repositories.policy_repository import PolicyRepository
from app.services.policy_loader import PolicyLoader
from app.services.question_loader import QuestionLoader


def test_official_policy_parsing_and_repository_retrieval(
    official_data_dir: Path,
    isolated_official_db: Path,
) -> None:
    doc = PolicyLoader().load(official_data_dir / "policy.md")
    assert doc.policy_version == "1 October 2026"
    assert doc.parent_section_count == 8
    assert doc.subsection_count == 30
    assert len(doc.sections) == 38

    repo = PolicyRepository(isolated_official_db)
    sec_3_1 = repo.get_section("3.1")
    assert sec_3_1 is not None
    assert sec_3_1.parent_section_id == "3"
    assert sec_3_1.is_parent is False
    assert sec_3_1.title == "Which products carry a warranty"
    assert "warranty_months" in sec_3_1.body_text
    assert "1" in sec_3_1.referenced_sections

    # Normalized citation formats supported by evaluate.py
    assert repo.get_section("§3.1") == sec_3_1
    assert repo.get_section("Section 3.1") == sec_3_1

    sec_2_1 = repo.get_section("2.1")
    assert sec_2_1 is not None
    assert sec_2_1.mentioned_rupee_amounts == [49, 499]

    sec_6_2 = repo.get_section("6.2")
    assert sec_6_2 is not None
    assert "1.7" in sec_6_2.referenced_sections

    parents = repo.list_sections(parent_only=True)
    assert [p.section_id for p in parents] == ["1", "2", "3", "4", "5", "6", "7", "8"]
    children_of_1 = repo.get_subsections_for_parent("1")
    assert [c.section_id for c in children_of_1] == ["1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7"]


def test_question_loader_ordering_and_conversation_isolation(
    official_data_dir: Path,
    tmp_path: Path,
) -> None:
    loader = QuestionLoader()
    dev_qs = loader.load_csv(official_data_dir / "questions_dev.csv")
    test_qs = loader.load_csv(official_data_dir / "questions_test.csv")

    assert len(dev_qs) == 40
    assert len(test_qs) == 150

    dev_threads = loader.group_conversations(dev_qs)
    test_threads = loader.group_conversations(test_qs)
    assert len(dev_threads) == 38
    assert sum(1 for t in dev_threads if len(t.turns) > 1) == 2
    assert len(test_threads) == 137
    assert sum(1 for t in test_threads if len(t.turns) > 1) == 8

    # Shuffle multi-turn rows in a temp CSV and verify loader sorts turns chronologically per conversation
    shuffled_csv = tmp_path / "shuffled_questions.csv"
    shuffled_csv.write_text(
        "question_id,conversation_id,turn,question_text\n"
        "Q-A2,C-ALPHA,2,TPE wali 600 ke andar\n"
        "Q-B1,C-BETA,1,black yoga mat ka price\n"
        "Q-A1,C-ALPHA,1,6 mm yoga mat chahiye\n",
        encoding="utf-8",
    )
    loaded = loader.load_csv(shuffled_csv)
    threads = {t.conversation_id: t for t in loader.group_conversations(loaded)}
    assert [t.question_id for t in threads["C-ALPHA"].turns] == ["Q-A1", "Q-A2"]
    assert [t.turn for t in threads["C-ALPHA"].turns] == [1, 2]
    assert [t.question_id for t in threads["C-BETA"].turns] == ["Q-B1"]

    # Gap in turns (turn 1 then turn 3) must fail validation
    gap_csv = tmp_path / "gap_questions.csv"
    gap_csv.write_text(
        "question_id,conversation_id,turn,question_text\n"
        "Q-G1,C-GAP,1,first turn\n"
        "Q-G3,C-GAP,3,skipped turn two\n",
        encoding="utf-8",
    )
    with pytest.raises(DatasetValidationError, match="Invalid turn ordering"):
        loader.load_csv(gap_csv)


def test_development_truth_strictly_isolated_from_production_code(official_data_dir: Path) -> None:
    loader = QuestionLoader()
    with pytest.raises(DatasetValidationError, match="prohibits reading ground-truth"):
        loader.load_csv(official_data_dir / "questions_dev_truth.jsonl")

    app_root = Path(__file__).resolve().parents[1] / "app"
    forbidden_identifiers = ("expected_action", "required_facts", "reference_answer", "clarify_candidate_ids")
    for py_file in app_root.rglob("*.py"):
        source = py_file.read_text(encoding="utf-8")
        for ident in forbidden_identifiers:
            assert ident not in source, f"Forbidden truth field {ident!r} referenced in {py_file}"
