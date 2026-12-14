"""Phase 2 regression tests for QueryNormalizer, Lexicon, EntityResolver, FTS5, and FAISS manifests."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.retrieval.contracts import (
    AttributeConstraint,
    ProductConstraints,
    RetrievalQuery,
)
from app.retrieval.entity_resolver import EntityResolver
from app.retrieval.faiss_index import FaissVectorIndex
from app.retrieval.index_manifest import StaleIndexError
from app.retrieval.lexical_search import LexicalSearchEngine, build_fts5_match_expression
from app.retrieval.lexicon import CatalogueLexicon
from app.retrieval.normalizer import QueryNormalizer
from app.retrieval.product_retrieval import ProductRetrievalEngine


@pytest.fixture(scope="module")
def shared_lexicon(isolated_official_db: Path) -> CatalogueLexicon:
    return CatalogueLexicon.build_from_sqlite(isolated_official_db)


def test_query_normalizer_camelcase_units_negations_and_model_numbers() -> None:
    norm = QueryNormalizer()

    # CamelCase decomposition & unit separation
    r1 = norm.normalize("Chargit RippleFlex 65W USB-C charger")
    assert r1.original_query == "Chargit RippleFlex 65W USB-C charger"
    assert "ripple flex" in r1.normalized_query
    assert "65 w" in r1.normalized_query
    assert "usb-c" in r1.normalized_query
    assert any(u.numeric_value == 65 and u.canonical_unit == "w" for u in r1.unit_mentions)

    # Joined volumes & litres
    r2 = norm.normalize("TerraFusion 500ml bottle and 2L kettle")
    assert "terra fusion" in r2.normalized_query
    assert "500 ml" in r2.normalized_query
    assert "2 l" in r2.normalized_query
    units = {(u.numeric_value, u.canonical_unit) for u in r2.unit_mentions}
    assert (500, "ml") in units and (2, "l") in units

    # Model numbers ('900', '200', 'X2') must NOT be treated as units or stripped
    r3 = norm.normalize("Zentrix DriftEdge 900 mouse not wireless")
    assert "drift edge 900" in r3.normalized_query
    assert r3.unit_mentions == []
    assert "not" in r3.negations_present
    assert "not" in r3.content_tokens

    # Hinglish negations & 'paraben free' preserved
    r4 = norm.normalize("facewash bina sulphate aur paraben free nahi")
    assert "bina" in r4.negations_present
    assert "free" in r4.negations_present
    assert "nahi" in r4.negations_present


def test_lexicon_extraction_across_all_5000_records(shared_lexicon: CatalogueLexicon) -> None:
    st = shared_lexicon.stats()
    assert st["total_products"] == 5000
    assert st["products_with_extracted_line"] == 5000
    assert st["brands"] == 51
    assert st["categories"] == 10
    assert st["sub_categories"] == 91
    assert st["attribute_keys"] == 158
    assert st["colours"] == 25
    assert st["materials"] == 67
    assert "SKU-002OFXUN" in shared_lexicon.product_ids


def test_entity_resolver_misspellings_camelcase_joined_and_short_token_guard(
    shared_lexicon: CatalogueLexicon,
) -> None:
    norm = QueryNormalizer()
    resolver = EntityResolver(shared_lexicon)

    # Exact SKU
    e_sku = resolver.resolve(norm.normalize("details for sku-002ofxun"))
    assert any(e.entity_type == "product_id" and e.canonical_value == "SKU-002OFXUN" for e in e_sku)

    # Misspelled brand ('Krida' -> 'Kridaa') + split CamelCase ('ion flex' -> 'IonFlex')
    e_typo = resolver.resolve(norm.normalize("Krida ion flex football"))
    brands = [e for e in e_typo if e.entity_type == "brand"]
    lines = [e for e in e_typo if e.entity_type == "product_line"]
    assert len(brands) == 1 and brands[0].canonical_value == "Kridaa"
    assert brands[0].match_method == "fuzzy_rapidfuzz_brand"
    assert len(lines) == 1 and lines[0].canonical_value == "IonFlex"

    # Joined/split brand ('urban loom' -> 'Urbanloom') + product-line typo ('terrafuzion' -> 'TerraFusion')
    e_joined = resolver.resolve(norm.normalize("urban loom shirt"))
    assert any(e.entity_type == "brand" and e.canonical_value == "Urbanloom" for e in e_joined)

    e_line_typo = resolver.resolve(norm.normalize("Funkari terrafuzion blocks"))
    assert any(e.entity_type == "product_line" and e.canonical_value == "TerraFusion" for e in e_line_typo)

    # Longest-phrase material matching ('cotton blend' != 'cotton')
    e_mat = resolver.resolve(norm.normalize("navy cotton blend kurta"))
    mats = [e.canonical_value for e in e_mat if e.entity_type == "material"]
    cols = [e.canonical_value for e in e_mat if e.entity_type == "colour"]
    assert mats == ["cotton blend"]
    assert cols == ["navy"]

    # Very short tokens ('tv', 'car', 'pen') must NOT fuzzily match unrelated brands
    e_short = resolver.resolve(norm.normalize("tv car"))
    assert [e for e in e_short if e.entity_type in ("brand", "product_line")] == []


def test_fts5_sanitization_empty_queries_and_identical_title_variants(
    isolated_official_db: Path,
    tmp_path: Path,
) -> None:
    indexes_dir = tmp_path / "indexes_fts"
    lex_eng = LexicalSearchEngine(isolated_official_db, indexes_dir)
    counts = lex_eng.ensure_built()
    assert counts["products_fts_count"] == 5000

    # Dangerous FTS5 operator characters must never raise OperationalError
    expr = build_fts5_match_expression(['"OR"', "NEAR/3", "65w*", "usb-c", "():^"])
    assert '"usb-c"' in expr

    norm = QueryNormalizer()
    assert lex_eng.search_products(norm.normalize("")) == []
    assert lex_eng.search_products(norm.normalize("??? *** () :")) == []

    # Engine without cached models_dir runs in explicit lexical+fuzzy fallback mode (never claims semantic active)
    empty_models_dir = tmp_path / "no_models_here"
    empty_models_dir.mkdir()
    engine = ProductRetrievalEngine(
        db_path=isolated_official_db,
        indexes_dir=indexes_dir,
        models_dir=empty_models_dir,
    )

    empty_res = engine.retrieve(RetrievalQuery(query="   ???   ", limit=5))
    assert empty_res.ranked_candidates == []
    assert empty_res.diagnostics.semantic_available is False

    # Identical title collision: both variants of 'Glowveda GlideGo Cherry Lip Balm 4.5 g' preserved
    dup_res = engine.retrieve(
        RetrievalQuery(query="Glowveda GlideGo Cherry Lip Balm 4.5 g", limit=10)
    )
    top_ids = {c.product_id for c in dup_res.ranked_candidates[:2]}
    assert top_ids == {"SKU-03TFZ2E5", "SKU-VE054I60"}
    assert dup_res.ambiguity.identical_title_collision is True
    assert dup_res.ambiguity.has_multiple_variants is True
    assert len(dup_res.ambiguity.distinct_prices) == 2


def test_exact_colours_materials_boolean_false_and_missing_attributes(
    isolated_official_db: Path,
    tmp_path: Path,
) -> None:
    engine = ProductRetrievalEngine(
        db_path=isolated_official_db,
        indexes_dir=tmp_path / "idx_constraints",
        models_dir=tmp_path / "no_models",
    )

    # Exact colour: blue != navy != teal; Exact material: cotton != cotton blend
    res_blue_cotton = engine.retrieve(
        RetrievalQuery(
            query="men shirt",
            limit=25,
            constraints=ProductConstraints(
                sub_category="Shirts",
                attribute_constraints=[
                    AttributeConstraint(key="colour", op="eq", value="blue"),
                    AttributeConstraint(key="material", op="eq", value="cotton"),
                ],
            ),
        )
    )
    assert res_blue_cotton.eligible_candidate_count > 0
    for cand in res_blue_cotton.ranked_candidates:
        assert cand.constraint_validation.passed is True
        assert cand.product.attributes["colour"] == "blue"
        assert cand.product.attributes["material"] == "cotton"

    # Boolean False vs Missing attribute
    res_false = engine.retrieve(
        RetrievalQuery(
            query="water resistant false",
            limit=20,
            auto_extract_constraints=False,
            constraints=ProductConstraints(
                attribute_constraints=[AttributeConstraint(key="water_resistant", op="eq", value=False)]
            ),
        )
    )
    assert res_false.eligible_candidate_count > 0
    for cand in res_false.ranked_candidates:
        assert "water_resistant" in cand.product.attributes
        assert cand.product.attributes["water_resistant"] is False

    res_missing = engine.retrieve(
        RetrievalQuery(
            query="running shoes",
            limit=15,
            auto_extract_constraints=False,
            constraints=ProductConstraints(
                sub_category="Running Shoes",
                attribute_constraints=[AttributeConstraint(key="water_resistant", op="missing")],
            ),
        )
    )
    assert res_missing.eligible_candidate_count > 0
    for cand in res_missing.ranked_candidates:
        assert "water_resistant" not in cand.product.attributes


def test_stale_faiss_index_detection_rejects_tampered_manifest(tmp_path: Path) -> None:
    real_indexes = Path(__file__).resolve().parents[2] / "storage" / "indexes"
    if not (real_indexes / "products.faiss").is_file():
        pytest.skip("Persisted FAISS index not yet built in FULL_CODE/storage/indexes.")

    copied_dir = tmp_path / "copied_indexes"
    copied_dir.mkdir()
    for fname in (
        "policies.faiss",
        "policies_vectors.npy",
        "policies_mapping.json",
        "policies_manifest.json",
    ):
        shutil.copy2(real_indexes / fname, copied_dir / fname)

    f_idx = FaissVectorIndex(copied_dir, "policies")

    # Wrong expected source checksum must raise StaleIndexError
    with pytest.raises(StaleIndexError, match="Source dataset checksum mismatch"):
        f_idx.load_validated(expected_source_sha256="0" * 64)

    # Tamper with vector file bytes so vectors_sha256 fails verification
    real_sha = f_idx.manifest_path.read_text(encoding="utf-8")
    import json

    orig_source_sha = json.loads(real_sha)["source_checksum_sha256"]
    with open(copied_dir / "policies_vectors.npy", "ab") as fh:
        fh.write(b"\x00\x01\x02\x03")

    with pytest.raises(StaleIndexError, match="checksum mismatch"):
        f_idx.load_validated(expected_source_sha256=orig_source_sha)
