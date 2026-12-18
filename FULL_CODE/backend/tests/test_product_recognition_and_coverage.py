"""Comprehensive automated regression & coverage suite for product recognition and out-of-catalogue handling."""

from __future__ import annotations

import pytest

from app.core.config import get_settings
from app.decision.reason_codes import DecisionReasonCode
from app.schemas.submission import FinalAction
from app.services.shopping_assistant import ShoppingAssistantService


@pytest.fixture(scope="module")
def isolated_assistant(tmp_path_factory: pytest.TempPathFactory) -> ShoppingAssistantService:
    s = get_settings()
    conv_db = tmp_path_factory.mktemp("cov") / "conversations.db"
    svc = ShoppingAssistantService(
        db_path=s.db_path,
        conversations_db_path=conv_db,
        indexes_dir=s.indexes_dir,
        models_dir=s.models_dir,
        embedding_model_name=s.embedding_model_name,
        enable_optional_llm=False,
    )
    svc.warmup()
    return svc


def test_all_10_categories_and_91_subcategories_recognized(isolated_assistant: ShoppingAssistantService) -> None:
    pe = isolated_assistant._intel_svc.retrieval_service.product_engine  # type: ignore[union-attr]
    lex = pe.lexicon
    assert len(lex.categories) == 10
    assert len(lex.sub_categories) == 91

    for cat in lex.categories:
        res = isolated_assistant.handle_turn(user_query=cat)
        assert res.response.action == FinalAction.ANSWER, f"Category {cat!r} failed: {res.diagnostics.reason_code}"
        assert res.response.cited_product_ids, f"Category {cat!r} returned no citations"

    for sc in lex.sub_categories:
        res = isolated_assistant.handle_turn(user_query=sc)
        assert res.response.action == FinalAction.ANSWER, f"Subcategory {sc!r} failed: {res.diagnostics.reason_code}"
        assert res.response.cited_product_ids, f"Subcategory {sc!r} returned no citations"


def test_all_5000_skus_and_titles_resolve_in_catalogue(isolated_assistant: ShoppingAssistantService) -> None:
    pe = isolated_assistant._intel_svc.retrieval_service.product_engine  # type: ignore[union-attr]
    lex = pe.lexicon
    assert lex.total_products == 5000

    for pid in lex.product_ids:
        norm = pe._normalizer.normalize(pid)
        ents = pe._entity_resolver.resolve(norm)
        assert any(e.entity_type == "product_id" and e.canonical_value == pid for e in ents), pid

    for title_low, expected_ids in lex.title_lower_to_ids.items():
        norm = pe._normalizer.normalize(title_low)
        ents = pe._entity_resolver.resolve(norm)
        exact_hits = lex.title_lower_to_ids.get(norm.unicode_clean.lower(), [])
        compact_hits = lex.title_compact_to_ids.get(norm.compact_query, [])
        has_line = any(e.entity_type == "product_line" for e in ents)
        assert exact_hits or compact_hits or has_line, f"Title failed resolution: {title_low!r}"
        assert expected_ids


def test_common_shopping_terms_and_synonyms_exist_and_absent(isolated_assistant: ShoppingAssistantService) -> None:
    existing_terms = [
        "wallet", "handbag", "laptop bag", "laptop sleeve", "charger", "power bank", "mouse",
        "keyboard", "earbuds", "shoes", "slippers", "sandals", "jeans", "shirt", "perfume",
        "shampoo", "water bottle", "lunch box", "notebook", "pen", "pencil", "calculator",
        "cricket bat", "football", "dumbbell", "yoga mat", "toys", "teddy bear", "soft toys",
        "headphones", "mixie", "blender", "blutooth speekers", "yoga matt", "tshirt", "powerbank",
    ]
    for q in existing_terms:
        r = isolated_assistant.handle_turn(user_query=q)
        assert r.response.action == FinalAction.ANSWER, f"Expected ANSWER for {q!r}, got {r.response.action} ({r.diagnostics.reason_code})"
        assert r.response.cited_product_ids, f"Missing citations for {q!r}"

    absent_terms = [
        "keychain", "key ring", "keyring", "purse", "belt", "sunglasses", "umbrella",
        "watch", "smartwatch", "mobile phone", "phone case", "monitor", "television",
        "refrigerator", "washing machine", "socks", "soap", "toothbrush",
        "keychain under 500", "umbrella under 1000", "keychain price", "watch price",
        "socks in stock", "blue umbrella", "kya keychain milega", "do you have belts",
    ]
    for q in absent_terms:
        r = isolated_assistant.handle_turn(user_query=q)
        assert r.response.action == FinalAction.REFUSE, f"Expected REFUSE for {q!r}, got {r.response.action} ({r.diagnostics.reason_code})"
        assert r.response.cited_product_ids == [], f"Out-of-catalogue {q!r} cited unrelated products: {r.response.cited_product_ids}"
        assert r.absent_product_term is not None, f"Expected absent_product_term for {q!r}"


def test_100_varied_out_of_catalogue_queries_never_hallucinate_matches(isolated_assistant: ShoppingAssistantService) -> None:
    ooc_items = [
        "keychain", "keyring", "belt", "purse", "umbrella", "watch", "wristwatch", "smartwatch",
        "socks", "soap", "toothbrush", "toothpaste", "conditioner", "shaving foam", "sunglasses",
        "spectacles", "eyeglasses", "key pouch", "tie", "bowtie", "scarf", "muffler", "beanie",
        "cap", "hat", "raincoat", "sweater", "blazer", "suit", "teapot", "coasters", "skirt",
        "lehenga", "dupatta", "slipon", "boots", "heels", "stiletto", "ankle socks", "door mat",
        "napkin", "blanket", "quilt", "mattress", "sofa", "couch", "chair", "dining table",
        "bookshelf", "placemat", "mirror", "clock", "wall clock", "alarm clock", "lamp",
        "table lamp", "candle", "scented candle", "vase", "photo frame", "stapler", "scissors",
        "glue stick", "tape dispenser", "whiteboard", "permanent marker", "highlighter", "doormat",
        "sharpener", "ruler", "feather duster", "globe", "microphone", "webcam", "router", "modem",
        "pendrive", "sd card", "external hard drive", "ssd", "gpu", "motherboard", "printer",
        "scanner", "projector", "television", "refrigerator", "microwave", "oven", "dishwasher",
        "washing machine", "vacuum cleaner", "air conditioner", "humidifier", "dishwasher soap",
        "detergent", "dish soap", "broom", "mop", "dustpan", "bucket", "mug", "coffee mug",
        "tea cup", "saucer", "spoon", "fork", "knife", "curtain rod", "bathrobe",
    ]
    assert len(ooc_items) >= 100
    for term in ooc_items:
        r = isolated_assistant.handle_turn(user_query=term)
        assert r.response.action == FinalAction.REFUSE, f"OOC item {term!r} gave {r.response.action} ({r.diagnostics.reason_code})"
        assert r.response.cited_product_ids == [], f"OOC item {term!r} cited SKUs: {r.response.cited_product_ids}"


def test_unmet_constraints_out_of_stock_ambiguity_gibberish_and_multiturn(isolated_assistant: ShoppingAssistantService) -> None:
    r_unmet = isolated_assistant.handle_turn(user_query="backpacks under 10")
    assert r_unmet.response.action == FinalAction.REFUSE
    assert r_unmet.diagnostics.reason_code == DecisionReasonCode.NO_ELIGIBLE_PRODUCTS
    assert r_unmet.response.cited_product_ids == []

    prod_repo = isolated_assistant._product_repo  # type: ignore[union-attr]
    oos_items, _ = prod_repo.list_products(stock_status="out_of_stock", limit=1)
    assert oos_items
    oos_sku = oos_items[0].product_id
    r_oos = isolated_assistant.handle_turn(user_query=f"Is {oos_sku} in stock?")
    assert r_oos.response.action == FinalAction.ANSWER
    assert oos_sku in r_oos.response.cited_product_ids
    assert "out of stock" in r_oos.response.answer_text.lower() or "out_of_stock" in r_oos.response.answer_text.lower()

    r_ambig = isolated_assistant.handle_turn(user_query="shoes price")
    assert r_ambig.response.action == FinalAction.CLARIFY
    assert r_ambig.response.cited_product_ids

    for gq in ("asdfghjkl", "xyz123", "something", "show options"):
        r_g = isolated_assistant.handle_turn(user_query=gq)
        assert r_g.response.action == FinalAction.CLARIFY, f"Expected CLARIFY for {gq!r}, got {r_g.response.action}"
        assert r_g.absent_product_term is None

    for hi in ("hello", "namaste"):
        r_hi = isolated_assistant.handle_turn(user_query=hi)
        assert r_hi.response.action == FinalAction.ANSWER
        assert r_hi.response.cited_product_ids == []

    conv = isolated_assistant.create_conversation()
    t1 = isolated_assistant.handle_turn(
        user_query="Backpacks under 2000",
        conversation_id=conv.conversation_id,
        session_token=conv.session_token,
    )
    assert t1.response.action == FinalAction.ANSWER and t1.response.cited_product_ids
    t2 = isolated_assistant.handle_turn(
        user_query="in stock only",
        conversation_id=conv.conversation_id,
        session_token=conv.session_token,
    )
    assert t2.response.action == FinalAction.ANSWER and t2.response.cited_product_ids
    t3 = isolated_assistant.handle_turn(
        user_query="keychain",
        conversation_id=conv.conversation_id,
        session_token=conv.session_token,
    )
    assert t3.response.action == FinalAction.REFUSE
    assert t3.response.cited_product_ids == []
    assert t3.absent_product_term == "keychain"
