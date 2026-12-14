"""Phase 4 tests for FastAPI chat/conversation routes, session ownership, and batch prediction CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_fastapi_chat_conversation_lifecycle_and_session_ownership(isolated_settings: Settings) -> None:
    app = create_app(isolated_settings)
    client = TestClient(app)

    # 1. GET /api/v1/decision/status
    st = client.get("/api/v1/decision/status")
    assert st.status_code == 200
    st_body = st.json()
    assert st_body["ready"] is True
    assert st_body["supported_actions"] == ["answer", "clarify", "refuse"]
    assert st_body["preliminary_safety_gate_active"] is True
    assert st_body["llm_inference_active"] is False

    # 2. POST /api/v1/conversations -> issues conversation_id + session_token
    created = client.post("/api/v1/conversations", json={"conversation_id": "C-API-SESSION-1"})
    assert created.status_code == 201
    c_body = created.json()
    cid = c_body["conversation_id"]
    tok = c_body["session_token"]
    assert cid == "C-API-SESSION-1"
    assert len(tok) >= 16

    # 3. POST /api/v1/chat Turn 1 & Turn 2 with matching X-Session-Token
    r1 = client.post(
        "/api/v1/chat",
        headers={"X-Session-Token": tok},
        json={"query": "What is the price of Boltek CoralMini keyboard?", "conversation_id": cid, "turn": 1},
    )
    assert r1.status_code == 200
    assert r1.json()["response"]["action"] == "clarify"

    r2 = client.post(
        "/api/v1/chat",
        headers={"X-Session-Token": tok},
        json={"query": "black", "conversation_id": cid, "turn": 2},
    )
    assert r2.status_code == 200
    assert r2.json()["response"]["action"] == "answer"
    assert r2.json()["response"]["cited_product_ids"] == ["SKU-KEANVF3Y"]

    # 4. Reading conversation or messages WITHOUT token or WITH wrong token must be denied (403)
    denied_no_tok = client.get(f"/api/v1/conversations/{cid}")
    assert denied_no_tok.status_code == 403
    assert denied_no_tok.json()["error"]["code"] == "CONVERSATION_ACCESS_DENIED"

    denied_bad_tok = client.get(
        f"/api/v1/conversations/{cid}/messages",
        headers={"X-Session-Token": "wrong-attacker-token"},
    )
    assert denied_bad_tok.status_code == 403

    # 5. Authorized GET state, GET messages, and DELETE conversation
    got_state = client.get(f"/api/v1/conversations/{cid}", headers={"X-Session-Token": tok})
    assert got_state.status_code == 200
    assert got_state.json()["current_turn"] == 2

    got_msgs = client.get(f"/api/v1/conversations/{cid}/messages", headers={"X-Session-Token": tok})
    assert got_msgs.status_code == 200
    assert got_msgs.json()["total_turns"] == 2

    deleted = client.delete(f"/api/v1/conversations/{cid}", headers={"X-Session-Token": tok})
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    after_del = client.get(f"/api/v1/conversations/{cid}", headers={"X-Session-Token": tok})
    assert after_del.status_code == 404

    if sys.platform == "darwin":
        assert "faiss" not in sys.modules


def test_batch_generate_predictions_cli_end_to_end(tmp_path: Path) -> None:
    full_code_dir = Path(__file__).resolve().parents[2]
    mini_csv = tmp_path / "mini_questions.csv"
    out_jsonl = tmp_path / "mini_predictions.jsonl"

    # Deliberately out-of-order rows for C-MINI to verify chronological turn ordering
    mini_csv.write_text(
        "question_id,conversation_id,turn,question_text\n"
        "Q-M2,C-MINI,2,black\n"
        "Q-M1,C-MINI,1,What is the price of Boltek CoralMini keyboard?\n"
        "Q-M3,C-SINGLE,1,Do you sell PlayStation 5?\n",
        encoding="utf-8",
    )

    proc = subprocess.run(
        [
            sys.executable,
            str(full_code_dir / "scripts" / "generate_predictions.py"),
            "--questions",
            str(mini_csv),
            "--out",
            str(out_jsonl),
        ],
        cwd=str(full_code_dir),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0
    rows = [json.loads(line) for line in out_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_qid = {r["question_id"]: r for r in rows}
    assert set(by_qid) == {"Q-M1", "Q-M2", "Q-M3"}
    assert by_qid["Q-M1"]["action"] == "clarify"
    assert by_qid["Q-M2"]["action"] == "answer"
    assert by_qid["Q-M2"]["cited_product_ids"] == ["SKU-KEANVF3Y"]
    assert by_qid["Q-M3"]["action"] == "refuse"
    assert by_qid["Q-M3"]["tokens_in"] == 0 and by_qid["Q-M3"]["tokens_out"] == 0
