"""End-to-end backend tests for Customer Feedback, Admin Dashboard, Auth & Sandbox Isolation."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.admin.auth import hash_password
from app.core.config import Settings, get_settings
from app.main import create_app


@pytest.fixture()
def isolated_feedback_app(tmp_path: Path):
    base = get_settings()
    sbx_dir = tmp_path / "sandbox"
    sbx_dir.mkdir(parents=True, exist_ok=True)
    fb_db = tmp_path / "feedback.db"
    conv_db = tmp_path / "conversations.db"

    admin_pw = "JuryTestPass!2026"
    cfg = Settings(
        data_dir=base.data_dir,
        db_path=base.db_path,
        conversations_db_path=conv_db,
        feedback_db_path=fb_db,
        indexes_dir=base.indexes_dir,
        sandbox_dir=sbx_dir,
        sandbox_db_path=sbx_dir / "sandbox_catalogue.db",
        sandbox_conversations_db_path=sbx_dir / "conversations.db",
        sandbox_indexes_dir=sbx_dir / "indexes",
        sandbox_admin_db_path=sbx_dir / "admin_state.db",
        admin_credentials_path=sbx_dir / ".admin_credentials.json",
        admin_username="jury_admin",
        admin_password_hash=hash_password(admin_pw),
        models_dir=base.models_dir,
        reports_dir=base.reports_dir,
        embedding_model_name=base.embedding_model_name,
        enable_optional_llm=False,
    )
    app = create_app(cfg)
    return app, cfg, admin_pw


def test_complete_feedback_to_admin_persistence_workflow(isolated_feedback_app) -> None:
    app, cfg, admin_pw = isolated_feedback_app

    with TestClient(app) as client:
        # 1. Customer searches unavailable product -> accurate refusal
        chat_r = client.post("/api/v1/chat", json={"query": "keychain"})
        assert chat_r.status_code == 200
        chat_data = chat_r.json()
        assert chat_data["response"]["action"] == "refuse"
        assert chat_data["response"]["cited_product_ids"] == []
        assert chat_data["absent_product_term"] == "keychain"
        cid = chat_data["conversation_id"]
        mid = chat_data["message_id"]
        tok = chat_data["session_token"]

        # Official & catalogue product count before feedback
        before_cnt = client.get("/api/v1/ready").json()["product_count"]
        assert before_cnt == 5000

        # 2. Customer submits missing product request
        fb_r = client.post(
            "/api/v1/feedback",
            headers={"X-Session-Token": tok},
            json={
                "conversation_id": cid,
                "message_id": mid,
                "question_id": chat_data["response"]["question_id"],
                "user_query": "keychain",
                "assistant_action": chat_data["response"]["action"],
                "assistant_answer_excerpt": chat_data["response"]["answer_text"][:200],
                "reason_code": chat_data["diagnostics"]["reason_code"],
                "cited_product_ids": [],
                "cited_policy_sections": [],
                "sentiment": "negative",
                "category": "missing_product",
                "requested_product_term": "leather keychain",
                "comment": "Would love brass or leather keychains under 500.",
            },
        )
        assert fb_r.status_code == 201
        fb_id = fb_r.json()["feedback"]["feedback_id"]
        assert fb_r.json()["persisted"] is True
        assert fb_r.json()["feedback"]["status"] == "Pending"

        # Feedback must NEVER auto-create products or alter catalogue counts
        assert client.get("/api/v1/ready").json()["product_count"] == 5000

        # 3. Duplicate submission is blocked cleanly with 409
        dup_r = client.post(
            "/api/v1/feedback",
            headers={"X-Session-Token": tok},
            json={
                "conversation_id": cid,
                "message_id": mid,
                "user_query": "keychain",
                "assistant_action": "refuse",
                "sentiment": "negative",
                "category": "missing_product",
                "requested_product_term": "leather keychain",
            },
        )
        assert dup_r.status_code == 409
        assert dup_r.json()["error"]["code"] == "DUPLICATE_FEEDBACK"

        # 4. Also submit an incorrect-answer feedback on a real product query & a positive thumbs-up
        c2 = client.post("/api/v1/chat", json={"query": "Show Wireless Earbuds under 2000"}).json()
        assert c2["response"]["action"] == "answer"
        fb2 = client.post(
            "/api/v1/feedback",
            headers={"X-Session-Token": c2["session_token"]},
            json={
                "conversation_id": c2["conversation_id"],
                "message_id": c2["message_id"],
                "user_query": "Show Wireless Earbuds under 2000",
                "assistant_action": c2["response"]["action"],
                "assistant_answer_excerpt": c2["response"]["answer_text"][:200],
                "reason_code": c2["diagnostics"]["reason_code"],
                "cited_product_ids": c2["response"]["cited_product_ids"],
                "cited_policy_sections": [],
                "sentiment": "negative",
                "category": "incorrect_price",
                "comment": "Price looked stale on one variant.",
            },
        )
        assert fb2.status_code == 201

        c3 = client.post("/api/v1/chat", json={"query": "Is shipping free?"}).json()
        fb3 = client.post(
            "/api/v1/feedback",
            headers={"X-Session-Token": c3["session_token"]},
            json={
                "conversation_id": c3["conversation_id"],
                "message_id": c3["message_id"],
                "user_query": "Is shipping free?",
                "assistant_action": c3["response"]["action"],
                "cited_product_ids": [],
                "cited_policy_sections": c3["response"]["cited_policy_sections"],
                "sentiment": "positive",
                "category": "other",
            },
        )
        assert fb3.status_code == 201

        # 5. Unauthenticated admin access MUST fail with 401
        assert client.get("/api/v1/admin/feedback").status_code == 401
        assert client.get("/api/v1/admin/feedback/summary").status_code == 401
        assert client.patch(f"/api/v1/admin/feedback/{fb_id}", json={"status": "Resolved"}).status_code == 401
        assert client.post("/api/v1/admin/products", json={"title": "Hack"}).status_code == 401

        # Wrong password rejected
        bad_login = client.post("/api/v1/admin/auth/login", json={"username": "jury_admin", "password": "wrong"})
        assert bad_login.status_code == 401

        # 6. Admin logs in, inspects dynamic stats & missing product requests, updates status
        login_r = client.post("/api/v1/admin/auth/login", json={"username": "jury_admin", "password": admin_pw})
        assert login_r.status_code == 200
        admin_token = login_r.json()["session_token"]
        # Cookie-based mutation WITHOUT X-Admin-CSRF must be blocked (403) when no Bearer header
        csrf_fail = client.patch(f"/api/v1/admin/feedback/{fb_id}", json={"status": "Under Review"})
        assert csrf_fail.status_code == 403

        headers = {"Authorization": f"Bearer {admin_token}"}
        summary = client.get("/api/v1/admin/feedback/summary", headers=headers).json()
        assert summary["total_feedback"] == 3
        assert summary["positive_count"] == 1
        assert summary["negative_count"] == 2
        assert summary["missing_product_count"] == 1
        assert summary["incorrect_answer_count"] == 1
        assert summary["pending_count"] == 3
        assert summary["top_missing_products"][0]["requested_term"] == "leather keychain"
        assert summary["top_missing_products"][0]["request_count"] == 1

        upd = client.patch(
            f"/api/v1/admin/feedback/{fb_id}",
            headers=headers,
            json={"status": "Under Review", "admin_notes": "Forwarded to merchandising team."},
        )
        assert upd.status_code == 200
        assert upd.json()["status"] == "Under Review"
        assert upd.json()["admin_notes"] == "Forwarded to merchandising team."
        assert upd.json()["reviewed_by"] == "jury_admin"

    # 7. Simulate full backend restart (new create_app instance pointing to same SQLite files)
    restarted_app = create_app(cfg)
    with TestClient(restarted_app) as client2:
        headers = {"Authorization": f"Bearer {admin_token}"}
        detail = client2.get(f"/api/v1/admin/feedback/{fb_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["status"] == "Under Review"
        assert detail.json()["admin_notes"] == "Forwarded to merchandising team."

        audit = client2.get("/api/v1/admin/feedback/audit", headers=headers).json()
        assert len(audit) == 1
        assert audit[0]["previous_status"] == "Pending"
        assert audit[0]["new_status"] == "Under Review"


def test_sandbox_catalogue_mutation_sync_keeps_official_immutable(isolated_feedback_app) -> None:
    app, _cfg, admin_pw = isolated_feedback_app
    with TestClient(app) as client:
        login_r = client.post("/api/v1/admin/auth/login", json={"username": "jury_admin", "password": admin_pw})
        assert login_r.status_code == 200
        headers = {"Authorization": f"Bearer {login_r.json()['session_token']}"}

        create_r = client.post(
            "/api/v1/admin/products",
            headers=headers,
            json={
                "product_id": "SKU-SBXKEY01",
                "title": "SaffronBrass BrassLoop Solid Brass Keychain",
                "brand": "SaffronBrass",
                "category": "Bags & Luggage",
                "sub_category": "Wallets",
                "description": "Durable machined solid brass keychain for everyday keys.",
                "attributes": {"material": "Brass", "colour": "Bronze"},
                "price_inr": 399,
                "mrp_inr": 599,
                "stock_status": "in_stock",
                "rating": 4.8,
                "review_count": 12,
            },
        )
        assert create_r.status_code == 201
        assert create_r.json()["product"]["product_id"] == "SKU-SBXKEY01"
        assert create_r.json()["sync_status"]["fts5_current"] is True

        # Visible in sandbox mode, NEVER in official mode
        assert client.get("/api/v1/products/SKU-SBXKEY01", headers={"X-Catalogue-Mode": "sandbox"}).status_code == 200
        assert client.get("/api/v1/products/SKU-SBXKEY01").status_code == 404
        assert client.get("/api/v1/ready").json()["product_count"] == 5000
        assert client.get("/api/v1/ready?catalogue_mode=sandbox").json()["product_count"] == 5001

        # Sandbox chat finds the newly added product immediately
        sbx_chat = client.post(
            "/api/v1/chat?catalogue_mode=sandbox",
            json={"query": "SKU-SBXKEY01 price"},
        )
        assert sbx_chat.status_code == 200
        assert sbx_chat.json()["response"]["action"] == "answer"
        assert "SKU-SBXKEY01" in sbx_chat.json()["response"]["cited_product_ids"]

        # Official chat still preserves immutable 5,000-product catalogue
        off_chat = client.post("/api/v1/chat", json={"query": "SKU-SBXKEY01 price"})
        assert off_chat.status_code == 200
        assert off_chat.json()["response"]["action"] == "refuse"
