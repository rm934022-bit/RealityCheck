"""Security, input validation, path-sanitization, and clean-architecture regression tests."""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import MAX_REQUEST_BODY_BYTES, Settings
from app.main import create_app


def test_http_security_headers_and_strict_cors(isolated_settings: Settings) -> None:
    app = create_app(settings_override=isolated_settings)
    client = TestClient(app)

    res = client.get("/api/v1/health", headers={"Origin": "http://127.0.0.1:8000"})
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "same-origin"
    assert res.headers.get("access-control-allow-origin") == "http://127.0.0.1:8000"

    disallowed = client.get("/api/v1/health", headers={"Origin": "https://evil.example.com"})
    assert disallowed.status_code == 200
    assert "access-control-allow-origin" not in disallowed.headers


def test_payload_too_large_rejected_cleanly(isolated_settings: Settings) -> None:
    app = create_app(settings_override=isolated_settings)
    client = TestClient(app)

    oversized_cl = str(MAX_REQUEST_BODY_BYTES + 1024)
    res = client.post(
        "/api/v1/chat",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": oversized_cl},
    )
    assert res.status_code == 413
    body = res.json()
    assert body["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_database_not_ready_hides_internal_paths(isolated_settings: Settings, tmp_path: Path) -> None:
    missing_cfg = isolated_settings.model_copy(update={"db_path": tmp_path / "secret_dir" / "missing.db"})
    app = create_app(settings_override=missing_cfg)
    client = TestClient(app)

    res = client.get("/api/v1/ready")
    assert res.status_code == 503
    payload = res.json()["error"]
    assert payload["code"] == "DATABASE_NOT_READY"
    assert str(tmp_path) not in payload["message"]
    assert "db_path" not in payload["details"]
    assert "path" not in payload["details"]


def test_factgate_verify_request_rejects_oversized_text(isolated_settings: Settings) -> None:
    app = create_app(settings_override=isolated_settings)
    client = TestClient(app)

    res = client.post(
        "/api/v1/verification/verify",
        json={
            "action": "answer",
            "answer_text": "A" * 20_500,
        },
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "REQUEST_VALIDATION_ERROR"


def test_no_circular_imports_across_app_packages() -> None:
    app_pkg_dir = Path(__file__).resolve().parents[1] / "app"
    mod_names = [m.name for m in pkgutil.walk_packages([str(app_pkg_dir)], prefix="app.")]
    assert len(mod_names) >= 60
    for name in mod_names:
        mod = importlib.import_module(name)
        assert mod is not None
