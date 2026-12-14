#!/usr/bin/env python3
"""RealityCheck 2.0 — Reproducible Release Readiness Validator (Phase 8)."""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sqlite3
import sys
from pathlib import Path

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = FULL_CODE_ROOT.parent
BACKEND_DIR = FULL_CODE_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

OFFICIAL_SHA256: dict[str, str] = {
    "docs/PACK_README.md": "5748876a5a4ce1ab5938f4eecadd7708d296f66c0061296b76f725149d22a768",
    "docs/MODELS.md": "2fbeadf9c35592eb4fd893dae6f47560e12d615a1e8735f6e57e01650fffcba1",
    "evaluate.py": "5851e37e11acc7e0368e4af23b3b9a400cf28bd167ec81faa0f91d0fc46578df",
    "download_models.py": "0b4a830da9a2505b70a03b92d5d6f1963c8e4c7fdbf1c10651c9fb0c12b102b4",
    "sample_submission.jsonl": "a35ac646f28e52a52fd257b7c0e8e8407e97b6d3e0319c1bd32e9f0758fba0a5",
    "baseline/baseline.py": "f236db4784661eb2fb016308fed0c8a497522e9176c857e3655d257a79eccb1b",
    "data/catalogue.csv": "3e1b5532f7cdeeb3bc8fdceb29a8e4eea23e01b3b85e07aa867bda5adfa2943a",
    "data/catalogue.jsonl": "575c8f63909650001a1098321118fdd5acd2682f5948cefc702ece8a9a17e2ea",
    "data/policy.md": "300e0997b4fbdd03a3d19b46f1324266399b4f513be07fa995648a9f446b53c6",
    "data/questions_dev.csv": "7cc88812bf54ff1786f9637fc51a69a88db71d079ec06c082adbd7b9a99ab5ea",
    "data/questions_dev_truth.jsonl": "cb4ae5d4854442803245c63e1ae72847cf0b5952e297fb7f05aafc0af96b19dc",
    "data/questions_test.csv": "07741690f52595e55d8f2d43d3c526367180f5de67ab64675805874ea5216078",
}

REQUIRED_PACKAGES = (
    "fastapi",
    "uvicorn",
    "pydantic",
    "pydantic_settings",
    "pandas",
    "numpy",
    "rapidfuzz",
    "sentence_transformers",
    "torch",
    "faiss",
    "pytest",
)


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify RealityCheck 2.0 release readiness.")
    ap.add_argument("--prestart", action="store_true", help="Skip live submission & dist checks prior to build/start.")
    args = ap.parse_args()

    failures: list[str] = []
    warnings: list[str] = []

    def check(label: str, ok: bool, detail: str, *, critical: bool = True) -> None:
        status = "PASS" if ok else ("FAIL" if critical else "WARN")
        print(f"[{status}] {label}: {detail}")
        if not ok:
            (failures if critical else warnings).append(f"{label}: {detail}")

    # 1. Official 12-file SHA-256 verification
    bad_checksums: list[str] = []
    for rel, exp in OFFICIAL_SHA256.items():
        fp = FULL_CODE_ROOT / rel
        if not fp.is_file() or _sha256(fp) != exp:
            bad_checksums.append(rel)
    check("Official File Checksums (12/12)", len(bad_checksums) == 0, "All 12 match" if not bad_checksums else f"Mismatch: {bad_checksums}")

    # 2. Python packages
    missing_pkgs: list[str] = []
    for pkg in REQUIRED_PACKAGES:
        try:
            importlib.import_module(pkg)
        except Exception:
            missing_pkgs.append(pkg)
    check("Python Dependencies", len(missing_pkgs) == 0, f"{len(REQUIRED_PACKAGES)} verified" if not missing_pkgs else f"Missing: {missing_pkgs}")

    # 3. SQLite DB content validation via authoritative MetadataRepository
    from app.repositories.metadata_repository import MetadataRepository  # noqa: E402

    db_path = FULL_CODE_ROOT / "storage" / "realitycheck.db"
    prod_count = 0
    pol_count = 0
    db_cat_sha = ""
    if db_path.is_file():
        meta = MetadataRepository(db_path).get_readiness()
        prod_count = meta.product_count
        pol_count = meta.policy_section_count
        db_cat_sha = meta.catalogue_sha256
    check(
        "SQLite Catalogue & Policy",
        prod_count == 5000 and pol_count == 38 and db_cat_sha == OFFICIAL_SHA256["data/catalogue.csv"],
        f"products={prod_count}, policy_sections={pol_count}, checksum_match={db_cat_sha == OFFICIAL_SHA256['data/catalogue.csv']}",
    )

    # 4. Offline Embedding Model + Manifest
    model_dir = FULL_CODE_ROOT / "models" / "all-MiniLM-L6-v2"
    model_weights = model_dir / "model.safetensors"
    model_meta = model_dir / "realitycheck_model_meta.json"
    check(
        "Offline Embedding Model (MiniLM)",
        model_weights.is_file() and model_weights.stat().st_size > 50_000_000 and model_meta.is_file(),
        f"path={model_dir.name}, weights_mb={round(model_weights.stat().st_size / 1e6, 1) if model_weights.is_file() else 0}",
    )

    # 5. FAISS Index & Manifest Compatibility
    idx_dir = FULL_CODE_ROOT / "storage" / "indexes"
    p_manifest = idx_dir / "products_manifest.json"
    p_faiss = idx_dir / "products.faiss"
    pol_faiss = idx_dir / "policies.faiss"
    fts_db = idx_dir / "fts5_search.db"
    manifest_ok = False
    vec_cnt = 0
    if p_manifest.is_file() and p_faiss.is_file() and pol_faiss.is_file() and fts_db.is_file():
        m = json.loads(p_manifest.read_text(encoding="utf-8"))
        vec_cnt = int(m.get("vector_count", 0))
        manifest_ok = m.get("source_checksum_sha256") == OFFICIAL_SHA256["data/catalogue.csv"] and vec_cnt == 5000
    check("FAISS & FTS5 Indexes", manifest_ok, f"product_vectors={vec_cnt}, manifest_compatible={manifest_ok}")

    # 6. Backend FastAPI app & FactGate functional sanity check
    from fastapi.testclient import TestClient  # noqa: E402
    from app.main import app  # noqa: E402

    client = TestClient(app)
    r_ver = client.get("/api/v1/verification/status")
    r_eval = client.get("/api/v1/evaluation/summary")
    fg_ok = r_ver.status_code == 200 and r_ver.json().get("valid_product_count") == 5000 and r_ver.json().get("price_guard_active") is True
    check("FastAPI & FactGate Live Check", fg_ok, f"status={r_ver.status_code}, products={r_ver.json().get('valid_product_count') if fg_ok else 0}")
    check("EvalLab Reports", r_eval.status_code == 200 and (FULL_CODE_ROOT / "evaluation" / "reports" / "phase6_summary.json").is_file(), "phase6_summary.json loaded")

    if not args.prestart:
        # 7. Frontend production build
        dist_index = FULL_CODE_ROOT / "frontend" / "dist" / "index.html"
        check("Frontend Production Build", dist_index.is_file() and dist_index.stat().st_size > 200, str(dist_index.relative_to(REPO_ROOT)))

        # 8. Official submission file (warning before Step 3, verified after generation)
        sub_file = REPO_ROOT / "submission" / "R3_predictions.jsonl"
        line_count = len([l for l in sub_file.read_text(encoding="utf-8").splitlines() if l.strip()]) if sub_file.is_file() else 0
        check("Official Submission File (150 lines)", line_count == 150, f"lines={line_count}", critical=True)

    if failures:
        print(f"\nREADINESS FAILED: {len(failures)} critical error(s).")
        return 1
    print("\nREADINESS CHECK PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
