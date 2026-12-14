"""Shared pytest fixtures providing isolated SQLite test databases and read-only source verification."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

FULL_CODE_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = FULL_CODE_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.services.data_preparation import DataPreparationPipeline  # noqa: E402


@pytest.fixture(scope="session")
def official_data_dir() -> Path:
    return FULL_CODE_DIR / "data"


@pytest.fixture(scope="session")
def official_source_checksums(official_data_dir: Path) -> dict[str, str]:
    """Capture SHA-256 checksums before tests run to guarantee zero mutation of official files."""
    tracked = (
        "catalogue.csv",
        "catalogue.jsonl",
        "policy.md",
        "questions_dev.csv",
        "questions_dev_truth.jsonl",
        "questions_test.csv",
    )
    return {
        name: hashlib.sha256((official_data_dir / name).read_bytes()).hexdigest()
        for name in tracked
    }


@pytest.fixture(scope="session")
def isolated_official_db(tmp_path_factory: pytest.TempPathFactory, official_data_dir: Path) -> Path:
    """Build an isolated SQLite database in a temp directory from the official dataset."""
    tmp_root = tmp_path_factory.mktemp("realitycheck_phase1_db")
    db_path = tmp_root / "test_realitycheck.db"
    reports_dir = tmp_root / "reports"
    pipeline = DataPreparationPipeline(
        data_dir=official_data_dir,
        db_path=db_path,
        reports_dir=reports_dir,
        require_csv_jsonl_equivalence=True,
    )
    pipeline.run()
    return db_path


@pytest.fixture()
def isolated_settings(isolated_official_db: Path, official_data_dir: Path, tmp_path: Path) -> Settings:
    """Settings bound to the isolated test SQLite database."""
    return Settings(
        data_dir=official_data_dir,
        db_path=isolated_official_db,
        conversations_db_path=tmp_path / "test_conversations.db",
        reports_dir=tmp_path / "reports",
        default_page_size=20,
        max_page_size=100,
    )


@pytest.fixture(scope="session")
def phase3_intelligence_service(isolated_official_db: Path):
    """Session-scoped IntelligenceService bound to isolated_official_db."""
    from app.intelligence.intelligence_service import IntelligenceService

    return IntelligenceService(
        db_path=isolated_official_db,
        indexes_dir=FULL_CODE_DIR / "storage" / "indexes",
        models_dir=FULL_CODE_DIR / "models",
        embedding_model_name="all-MiniLM-L6-v2",
    )


@pytest.fixture(scope="session")
def phase3_planner(phase3_intelligence_service):
    """Session-scoped QueryPlanner for deterministic query-plan unit tests."""
    return phase3_intelligence_service.planner
