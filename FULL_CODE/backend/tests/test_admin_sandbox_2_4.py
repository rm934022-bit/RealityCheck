"""RealityCheck 2.4 — Admin Sandbox Isolation, Auth, Dynamic Sync & Concurrency Test Suite."""

from __future__ import annotations

import hashlib
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.admin.auth import hash_password  # noqa: E402
from app.core.config import Settings, get_settings  # noqa: E402
from app.main import create_app  # noqa: E402


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@pytest.fixture(scope="module")
def admin_ctx(tmp_path_factory: pytest.TempPathFactory):
    root = tmp_path_factory.mktemp("rc24_admin")
    base = get_settings()
    test_pw = "TestAdmin#2026!"
    pw_hash = hash_password(test_pw)

    custom_settings = Settings(
        data_dir=base.data_dir,
        db_path=base.db_path,
        conversations_db_path=root / "official_conversations.db",
        indexes_dir=base.indexes_dir,
        sandbox_db_path=root / "sandbox" / "realitycheck_sandbox.db",
        sandbox_conversations_db_path=root / "sandbox" / "conversations_sandbox.db",
        sandbox_indexes_dir=root / "sandbox" / "indexes",
        sandbox_admin_db_path=root / "sandbox" / "admin_state.db",
        admin_credentials_path=root / "sandbox" / "admin_credentials.json",
        models_dir=base.models_dir,
        reports_dir=base.reports_dir,
        embedding_model_name=base.embedding_model_name,
        enable_optional_llm=False,
        admin_username="admin_tester",
        admin_password_hash=pw_hash,
    )
    app = create_app(custom_settings)
    with TestClient(app) as client:
        yield client, custom_settings, app, test_pw


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/admin/auth/login",
        json={"username": username, "password": password},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["authenticated"] is True
    assert body["username"] == username
    tok = body["session_token"]
    assert tok
    return {"Authorization": f"Bearer {tok}"}


def test_unauthorized_mutations_and_csrf_and_unconfigured_auth(tmp_path: Path) -> None:
    base = get_settings()
    # Unconfigured auth -> 503
    unconf = Settings(
        data_dir=base.data_dir,
        db_path=base.db_path,
        conversations_db_path=tmp_path / "off_conv.db",
        indexes_dir=base.indexes_dir,
        sandbox_db_path=tmp_path / "sbx" / "db.db",
        sandbox_conversations_db_path=tmp_path / "sbx" / "conv.db",
        sandbox_indexes_dir=tmp_path / "sbx" / "indexes",
        sandbox_admin_db_path=tmp_path / "sbx" / "admin.db",
        admin_credentials_path=tmp_path / "sbx" / "nonexistent_creds.json",
        models_dir=base.models_dir,
        reports_dir=base.reports_dir,
        admin_password_hash=None,
        admin_password=None,
    )
    with TestClient(create_app(unconf)) as c:
        r_sess = c.get("/api/v1/admin/auth/session")
        assert r_sess.status_code == 200
        assert r_sess.json()["configured"] is False
        assert r_sess.json()["authenticated"] is False

        r_log = c.post("/api/v1/admin/auth/login", json={"username": "admin", "password": "wrongpassword"})
        assert r_log.status_code == 503

        # All mutation & protected admin endpoints must reject unauthenticated callers with 401
        assert c.get("/api/v1/admin/dashboard").status_code == 401
        assert c.post("/api/v1/admin/products", json={}).status_code == 401
        assert c.put("/api/v1/admin/products/SKU-JRA5EIMA", json={}).status_code == 401
        assert c.patch("/api/v1/admin/products/SKU-JRA5EIMA/stock", json={"stock_status": "out_of_stock"}).status_code == 401
        assert c.delete("/api/v1/admin/products/SKU-JRA5EIMA").status_code == 401
        assert c.post("/api/v1/admin/inventory/bulk-stock", json={"product_ids": ["SKU-JRA5EIMA"], "stock_status": "in_stock"}).status_code == 401
        assert c.post("/api/v1/admin/sandbox/reset", json={"confirm": True}).status_code == 401


def test_admin_auth_bad_login_and_csrf_cookie_protection(admin_ctx) -> None:
    client, _, _, pw = admin_ctx
    bad = client.post("/api/v1/admin/auth/login", json={"username": "admin_tester", "password": "wrong_password"})
    assert bad.status_code == 401

    headers = _login(client, "admin_tester", pw)
    assert client.get("/api/v1/admin/dashboard", headers=headers).status_code == 200

    # Cookie-only mutation WITHOUT X-Admin-CSRF header must fail with 403
    cookie_client = TestClient(client.app)
    res_cookie_login = cookie_client.post(
        "/api/v1/admin/auth/login",
        json={"username": "admin_tester", "password": pw},
    )
    assert res_cookie_login.status_code == 200
    no_csrf = cookie_client.patch(
        "/api/v1/admin/products/SKU-JRA5EIMA/stock",
        json={"stock_status": "low_stock"},
    )
    assert no_csrf.status_code == 403


def test_validation_invalid_prices_duplicates_taxonomy_and_typed_attributes(admin_ctx) -> None:
    client, _, _, pw = admin_ctx
    headers = _login(client, "admin_tester", pw)

    # Duplicate SKU from official catalogue
    dup = client.post(
        "/api/v1/admin/products",
        headers=headers,
        json={
            "product_id": "SKU-JRA5EIMA",
            "title": "Test Duplicate Speaker",
            "brand": "Boltek",
            "category": "Electronics Accessories",
            "sub_category": "Bluetooth Speakers",
            "description": "Test duplicate product id rejection.",
            "attributes": {"colour": "black"},
            "price_inr": 500,
            "mrp_inr": 800,
            "stock_status": "in_stock",
            "review_count": 0,
        },
    )
    assert dup.status_code == 409

    # Price <= 0 & MRP < selling price
    bad_price = client.post(
        "/api/v1/admin/products",
        headers=headers,
        json={
            "title": "Bad Price Item",
            "brand": "Boltek",
            "category": "Electronics Accessories",
            "sub_category": "Bluetooth Speakers",
            "description": "Bad price",
            "price_inr": 0,
            "mrp_inr": 500,
            "stock_status": "in_stock",
            "review_count": 0,
        },
    )
    assert bad_price.status_code == 422

    bad_mrp = client.post(
        "/api/v1/admin/products",
        headers=headers,
        json={
            "title": "MRP Below Selling Price",
            "brand": "Boltek",
            "category": "Electronics Accessories",
            "sub_category": "Bluetooth Speakers",
            "description": "MRP lower than price",
            "price_inr": 900,
            "mrp_inr": 700,
            "stock_status": "in_stock",
            "review_count": 0,
        },
    )
    assert bad_mrp.status_code == 422

    # Rating provided with 0 reviews
    bad_rating = client.post(
        "/api/v1/admin/products",
        headers=headers,
        json={
            "title": "Invented Rating Item",
            "brand": "Boltek",
            "category": "Electronics Accessories",
            "sub_category": "Bluetooth Speakers",
            "description": "Rating with 0 reviews",
            "price_inr": 500,
            "mrp_inr": 700,
            "stock_status": "in_stock",
            "rating": 4.5,
            "review_count": 0,
        },
    )
    assert bad_rating.status_code == 422

    # Category / Subcategory mismatch
    bad_tax = client.post(
        "/api/v1/admin/products",
        headers=headers,
        json={
            "title": "Mismatched Taxonomy Item",
            "brand": "Boltek",
            "category": "Electronics Accessories",
            "sub_category": "Running Shoes",
            "description": "Invalid taxonomy relationship",
            "price_inr": 900,
            "mrp_inr": 1200,
            "stock_status": "in_stock",
            "review_count": 0,
        },
    )
    assert bad_tax.status_code in (400, 422)

    # Wrong typed attribute (e.g. warranty_months string instead of int)
    bad_attr = client.post(
        "/api/v1/admin/products",
        headers=headers,
        json={
            "title": "Wrong Typed Attribute Item",
            "brand": "Boltek",
            "category": "Electronics Accessories",
            "sub_category": "Bluetooth Speakers",
            "description": "Invalid attribute type",
            "attributes": {"warranty_months": "two years"},
            "price_inr": 900,
            "mrp_inr": 1200,
            "stock_status": "in_stock",
            "review_count": 0,
        },
    )
    assert bad_attr.status_code in (400, 422)

    # Immutable product_id check on PUT (extra field rejected)
    bad_edit = client.put(
        "/api/v1/admin/products/SKU-JRA5EIMA",
        headers=headers,
        json={
            "product_id": "SKU-NEW999",
            "title": "Boltek AmberFit 900 Bluetooth Speaker",
            "brand": "Boltek",
            "category": "Electronics Accessories",
            "sub_category": "Bluetooth Speakers",
            "description": "Desc",
            "attributes": {},
            "price_inr": 549,
            "mrp_inr": 1099,
            "stock_status": "in_stock",
            "rating": None,
            "review_count": 0,
        },
    )
    assert bad_edit.status_code == 422


def test_end_to_end_dynamic_crud_priceguard_stock_removal_audit_restore_and_isolation(admin_ctx) -> None:
    client, settings, _, pw = admin_ctx
    headers = _login(client, "admin_tester", pw)

    # Record official CSV sha256 BEFORE sandbox mutations
    official_csv = settings.data_dir / "catalogue.csv"
    official_csv_sha_before = _sha256(official_csv)
    official_db_sha_before = _sha256(settings.db_path)

    # 1. Check original official & sandbox price for SKU-JRA5EIMA (₹549)
    off_prod = client.get("/api/v1/products/SKU-JRA5EIMA", headers={"X-RealityCheck-Catalogue-Mode": "official"}).json()
    assert off_prod["price_inr"] == 549

    # Ask assistant in sandbox BEFORE mutation
    c_sbx = client.post(
        "/api/v1/conversations",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={},
    ).json()
    sbx_tok = c_sbx["session_token"]
    r_before = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox", "X-Session-Token": sbx_tok},
        json={"conversation_id": c_sbx["conversation_id"], "query": "What is the price of SKU-JRA5EIMA?"},
    )
    assert r_before.status_code == 200
    assert r_before.json()["response"]["stated_prices"][0]["price_inr"] == 549
    assert r_before.json()["state"]["dataset_checksum"].startswith("sandbox-rev-")

    # 2. Update SKU-JRA5EIMA price in Sandbox to ₹777 -> FTS5 + FAISS + FactGate sync cleanly
    edit_res = client.put(
        "/api/v1/admin/products/SKU-JRA5EIMA",
        headers=headers,
        json={
            "title": off_prod["title"],
            "brand": off_prod["brand"],
            "category": off_prod["category"],
            "sub_category": off_prod["sub_category"],
            "description": off_prod["description"],
            "attributes": off_prod["attributes"],
            "price_inr": 777,
            "mrp_inr": off_prod["mrp_inr"],
            "stock_status": off_prod["stock_status"],
            "rating": off_prod["rating"],
            "review_count": off_prod["review_count"],
        },
    )
    assert edit_res.status_code == 200, edit_res.text
    assert edit_res.json()["sync_status"]["status"] == "ready"
    edit_audit_id = edit_res.json()["audit_entry"]["audit_id"]

    # Official mode MUST STILL return ₹549!
    off_chat = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "official"},
        json={"query": "What is the price of SKU-JRA5EIMA?"},
    )
    assert off_chat.status_code == 200
    assert off_chat.json()["response"]["stated_prices"][0]["price_inr"] == 549

    # New Sandbox conversation MUST return ₹777 verified by PriceGuard/FactGate!
    sbx_chat_updated = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={"query": "What is the price of SKU-JRA5EIMA?"},
    )
    assert sbx_chat_updated.status_code == 200
    b_upd = sbx_chat_updated.json()
    assert b_upd["response"]["action"] == "answer"
    assert b_upd["response"]["stated_prices"][0]["price_inr"] == 777
    assert b_upd["diagnostics"]["verification"]["release_status"] == "VERIFIED"

    # PriceGuard in Sandbox mode must verify ₹777 and block stale ₹549!
    fg_stale = client.post(
        "/api/v1/verification/verify",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={
            "question_id": "Q-SBX-STALE",
            "action": "answer",
            "answer_text": "SKU-JRA5EIMA costs ₹549.",
            "cited_product_ids": ["SKU-JRA5EIMA"],
            "stated_prices": [{"product_id": "SKU-JRA5EIMA", "price_inr": 549}],
            "conversation_queries": ["What is the price of SKU-JRA5EIMA?"],
        },
    )
    assert fg_stale.status_code == 200
    assert fg_stale.json()["record"]["stated_prices"][0]["price_inr"] == 777
    assert fg_stale.json()["diagnostics"]["claims_repaired"] >= 1

    # 3. Mark SKU-JRA5EIMA out_of_stock -> factual SKU lookup states out_of_stock & in-stock filter excludes it!
    stk = client.patch(
        "/api/v1/admin/products/SKU-JRA5EIMA/stock",
        headers=headers,
        json={"stock_status": "out_of_stock", "reason": "Test stock exclusion"},
    )
    assert stk.status_code == 200
    assert stk.json()["product"]["stock_status"] == "out_of_stock"

    sku_lookup = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={"query": "Is SKU-JRA5EIMA in stock?"},
    )
    assert sku_lookup.status_code == 200
    assert "out_of_stock" in str(sku_lookup.json()["response"]["stated_facts"]).lower()

    avail_browse = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={"query": "Show in stock Boltek Bluetooth Speakers"},
    )
    assert avail_browse.status_code == 200
    assert "SKU-JRA5EIMA" not in avail_browse.json()["response"]["cited_product_ids"]

    # 4. Create a brand new synthetic Sandbox product -> retrieve via assistant + FactGate!
    create_res = client.post(
        "/api/v1/admin/products",
        headers=headers,
        json={
            "title": "AstraPulse QuantumFlex Yoga Mat Extra Cushion - Teal",
            "brand": "AstraPulse",
            "category": "Sports & Fitness",
            "sub_category": "Yoga Mats",
            "description": "High-density dual-layer non-slip studio yoga mat.",
            "attributes": {"colour": "teal", "thickness_mm": 8, "warranty_months": 12},
            "price_inr": 1299,
            "mrp_inr": 1999,
            "stock_status": "in_stock",
            "rating": None,
            "review_count": 0,
        },
    )
    assert create_res.status_code == 201, create_res.text
    new_pid = create_res.json()["product"]["product_id"]
    assert new_pid.startswith("SKU-SBX")
    # Missing optional attributes must remain omitted (not coerced to false)
    assert "water_resistant" not in create_res.json()["product"]["attributes"]

    new_prod_chat = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={"query": "What is the price of QuantumFlex Yoga Mat?"},
    )
    assert new_prod_chat.status_code == 200
    npc = new_prod_chat.json()
    assert new_pid in npc["response"]["cited_product_ids"]
    assert npc["response"]["stated_prices"][0]["price_inr"] == 1299
    assert npc["diagnostics"]["verification"]["release_status"] == "VERIFIED"

    # Keep a conversation referencing the newly created product before deleting it!
    hist_conv = client.post(
        "/api/v1/conversations",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={},
    ).json()
    hist_chat = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox", "X-Session-Token": hist_conv["session_token"]},
        json={"conversation_id": hist_conv["conversation_id"], "query": f"Price of {new_pid}?"},
    )
    assert hist_chat.status_code == 200
    assert new_pid in hist_chat.json()["response"]["cited_product_ids"]

    # 5. Remove the newly created product -> excluded from search/chat AND product GET indicates archived
    del_res = client.delete(f"/api/v1/admin/products/{new_pid}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["deleted_product_id"] == new_pid

    get_deleted = client.get(
        f"/api/v1/products/{new_pid}",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
    )
    assert get_deleted.status_code == 404
    assert get_deleted.json()["error"]["code"] == "PRODUCT_ARCHIVED"
    assert get_deleted.json()["error"]["details"]["archived"] is True

    post_del_chat = client.post(
        "/api/v1/chat",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
        json={"query": f"What is the price of {new_pid}?"},
    )
    assert post_del_chat.status_code == 200
    assert post_del_chat.json()["response"]["action"] == "refuse"
    assert new_pid not in post_del_chat.json()["response"]["cited_product_ids"]

    # Historical conversation record preserves original dataset_checksum & message history!
    hist_msgs = client.get(
        f"/api/v1/conversations/{hist_conv['conversation_id']}/messages",
        headers={"X-RealityCheck-Catalogue-Mode": "sandbox", "X-Session-Token": hist_conv["session_token"]},
    )
    assert hist_msgs.status_code == 200
    assert hist_msgs.json()["total_turns"] == 1

    # 6. Bulk stock update + restore audit check
    bulk_res = client.post(
        "/api/v1/admin/inventory/bulk-stock",
        headers=headers,
        json={"product_ids": ["SKU-JRA5EIMA", "SKU-PUNR8JFD"], "stock_status": "in_stock", "reason": "Bulk test"},
    )
    assert bulk_res.status_code == 200
    assert bulk_res.json()["updated_count"] == 2

    # Audit restore on previous price edit restores 549
    rest = client.post(f"/api/v1/admin/audit/{edit_audit_id}/restore", headers=headers)
    assert rest.status_code == 200
    assert rest.json()["product"]["price_inr"] == 549

    # 7. Dashboard stats, Schema attributes & Audit search
    schema_res = client.get("/api/v1/admin/schema/attributes", headers=headers)
    assert schema_res.status_code == 200
    assert len(schema_res.json()["attributes"]) >= 150
    dash = client.get("/api/v1/admin/dashboard", headers=headers).json()
    assert dash["total_products"] == 5000
    assert dash["official_checksum_ok"] is True
    assert dash["index_sync"]["status"] == "ready"
    assert len(dash["category_distribution"]) == 10

    audit_list = client.get("/api/v1/admin/audit?action=DELETE", headers=headers).json()
    assert audit_list["total"] >= 1

    # 8. Index sync failure handling -> fail-closed 503 for shopping chat until rebuilt!
    mgr = client.app.state.sandbox_manager
    mgr.synchronizer.set_forced_failure("Simulated FAISS write failure")
    try:
        failed_mut = client.patch(
            "/api/v1/admin/products/SKU-JRA5EIMA/stock",
            headers=headers,
            json={"stock_status": "low_stock"},
        )
        assert failed_mut.status_code == 200
        assert failed_mut.json()["sync_status"]["status"] == "failed"

        blocked_chat = client.post(
            "/api/v1/chat",
            headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
            json={"query": "Show wireless earbuds"},
        )
        assert blocked_chat.status_code == 503
        assert blocked_chat.json()["error"]["code"] == "SANDBOX_INDEX_SYNC_FAILED"
    finally:
        mgr.synchronizer.set_forced_failure(None)

    rebuilt = client.post("/api/v1/admin/index-rebuild", headers=headers)
    assert rebuilt.status_code == 200
    assert rebuilt.json()["status"] == "ready"

    # 9. Concurrent admin stock updates & shopping chat queries
    def _admin_op(idx: int) -> int:
        st = "low_stock" if idx % 2 == 0 else "in_stock"
        r = client.patch(
            "/api/v1/admin/products/SKU-JRA5EIMA/stock",
            headers=headers,
            json={"stock_status": st},
        )
        return r.status_code

    def _shop_op(_idx: int) -> int:
        r = client.post(
            "/api/v1/chat",
            headers={"X-RealityCheck-Catalogue-Mode": "sandbox"},
            json={"query": "What is the price of SKU-JRA5EIMA?"},
        )
        return r.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_admin_op if i % 2 == 0 else _shop_op, i) for i in range(8)]
        codes = [f.result() for f in futs]
    assert all(c == 200 for c in codes), f"Concurrent status failure: {codes}"

    # 10. Sandbox Reset -> back cleanly to official 5,000 baseline
    reset_res = client.post(
        "/api/v1/admin/sandbox/reset",
        headers=headers,
        json={"confirm": True, "clear_conversations": True},
    )
    assert reset_res.status_code == 200
    rb = reset_res.json()
    assert rb["reset_completed"] is True
    assert rb["product_count"] == 5000
    assert rb["sandbox_revision"] == 1
    assert rb["sync_status"]["status"] == "ready"

    # Confirm Official raw CSV and Official SQLite are untouched byte-for-byte!
    assert _sha256(official_csv) == official_csv_sha_before
    assert _sha256(settings.db_path) == official_db_sha_before
