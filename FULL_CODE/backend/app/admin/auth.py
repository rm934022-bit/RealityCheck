"""Secure PBKDF2-HMAC-SHA256 admin authentication, CSRF guard, rate limiting & SQLite sessions."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request, Response

from app.core.config import Settings

PBKDF2_ITERATIONS: int = 310_000
ADMIN_SESSION_COOKIE: str = "rc_admin_session"

_ADMIN_SESSIONS_DDL = """
CREATE TABLE IF NOT EXISTS admin_sessions (
    token_sha256 TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    expires_at_utc TEXT NOT NULL,
    revoked_at_utc TEXT
);
CREATE INDEX IF NOT EXISTS idx_admin_sessions_exp ON admin_sessions(expires_at_utc);
"""


def hash_password(plain_password: str, *, salt_hex: str | None = None) -> str:
    """Create a salted PBKDF2-HMAC-SHA256 password hash string."""
    if not isinstance(plain_password, str) or len(plain_password) < 8:
        raise ValueError("Admin password must be at least 8 characters.")
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(plain_password: str, encoded_hash: str) -> bool:
    """Verify a password against a stored PBKDF2-HMAC-SHA256 hash using constant-time compare."""
    try:
        scheme, iter_s, salt_hex, expected_hex = encoded_hash.strip().split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iters = int(iter_s)
        if iters < 100_000:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except Exception:
        return False

    actual = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, iters)
    return hmac.compare_digest(actual, expected)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class AdminAuthManager:
    """Manages non-hardcoded PBKDF2 admin credentials, rate limiting, and SQLite sessions."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._db_path = settings.sandbox_admin_db_path.resolve()
        self._creds_path = settings.admin_credentials_path.resolve()
        self._lock = threading.RLock()
        self._failed_attempts: dict[str, list[float]] = {}
        self._ephemeral_secret = (settings.admin_session_secret or "").encode("utf-8") or secrets.token_bytes(32)
        self._cached_env_hash: str | None = None
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(_ADMIN_SESSIONS_DDL)
                conn.commit()
            finally:
                conn.close()

    def _resolve_configured_credentials(self) -> tuple[str, str] | None:
        """Resolve (username, password_hash) strictly from env vars or local gitignored file."""
        env_hash = (self._settings.admin_password_hash or "").strip()
        if env_hash:
            return (self._settings.admin_username.strip() or "admin"), env_hash

        env_pw = self._settings.admin_password
        if env_pw and env_pw.strip():
            with self._lock:
                if self._cached_env_hash is None:
                    self._cached_env_hash = hash_password(env_pw.strip())
                return (self._settings.admin_username.strip() or "admin"), self._cached_env_hash

        if self._creds_path.is_file():
            try:
                data = json.loads(self._creds_path.read_text(encoding="utf-8"))
                u = str(data.get("username") or "").strip()
                h = str(data.get("password_hash") or "").strip()
                if u and h.startswith("pbkdf2_sha256$"):
                    return u, h
            except Exception:
                return None
        return None

    @property
    def is_configured(self) -> bool:
        return self._resolve_configured_credentials() is not None

    def _check_rate_limit(self, client_key: str) -> None:
        now = time.monotonic()
        with self._lock:
            recent = [ts for ts in self._failed_attempts.get(client_key, []) if now - ts < 60.0]
            self._failed_attempts[client_key] = recent
            if len(recent) >= 8:
                raise HTTPException(
                    status_code=429,
                    detail="Too many failed login attempts. Wait 60 seconds and try again.",
                )

    def _record_failure(self, client_key: str) -> None:
        now = time.monotonic()
        with self._lock:
            bucket = self._failed_attempts.setdefault(client_key, [])
            bucket.append(now)
            self._failed_attempts[client_key] = [ts for ts in bucket if now - ts < 60.0]

    def _clear_failures(self, client_key: str) -> None:
        with self._lock:
            self._failed_attempts.pop(client_key, None)

    def login(
        self,
        *,
        username: str,
        password: str,
        client_key: str,
        response: Response,
        secure_cookie: bool = False,
    ) -> dict[str, Any]:
        self._check_rate_limit(client_key)
        creds = self._resolve_configured_credentials()
        if creds is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    "Admin authentication is not configured. Set REALITYCHECK_ADMIN_PASSWORD_HASH "
                    "or run python FULL_CODE/scripts/configure_admin.py."
                ),
            )
        expected_user, expected_hash = creds
        user_ok = hmac.compare_digest(username.strip(), expected_user)
        pw_ok = verify_password(password, expected_hash)
        if not (user_ok and pw_ok):
            self._record_failure(client_key)
            raise HTTPException(status_code=401, detail="Invalid administrator username or password.")

        self._clear_failures(client_key)
        raw_token = secrets.token_urlsafe(32)
        sig = hmac.new(self._ephemeral_secret, raw_token.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        full_token = f"{raw_token}.{sig}"
        token_hash = _hash_token(full_token)

        now_dt = datetime.now(timezone.utc)
        ttl_seconds = max(3600, int(self._settings.admin_session_ttl_hours) * 3600)
        exp_dt = now_dt + timedelta(seconds=ttl_seconds)
        now_iso = now_dt.isoformat()
        exp_iso = exp_dt.isoformat()

        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO admin_sessions (token_sha256, username, created_at_utc, expires_at_utc, revoked_at_utc) "
                    "VALUES (?, ?, ?, ?, NULL)",
                    (token_hash, expected_user, now_iso, exp_iso),
                )
                conn.commit()
            finally:
                conn.close()

        response.set_cookie(
            key=ADMIN_SESSION_COOKIE,
            value=full_token,
            httponly=True,
            secure=secure_cookie,
            samesite="lax",
            max_age=ttl_seconds,
            path="/api/v1/admin",
        )
        return {
            "authenticated": True,
            "configured": True,
            "username": expected_user,
            "expires_at_utc": exp_iso,
            "session_token": full_token,
        }

    def _extract_token(self, request: Request) -> str | None:
        auth_hdr = request.headers.get("Authorization", "").strip()
        if auth_hdr.lower().startswith("bearer "):
            tok = auth_hdr[7:].strip()
            if tok:
                return tok
        cookie_tok = request.cookies.get(ADMIN_SESSION_COOKIE)
        if cookie_tok and cookie_tok.strip():
            return cookie_tok.strip()
        return None

    def get_session_info(self, request: Request) -> dict[str, Any]:
        tok = self._extract_token(request)
        configured = self.is_configured
        if not tok:
            return {"authenticated": False, "configured": configured, "username": None, "expires_at_utc": None}
        tok_hash = _hash_token(tok)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT username, expires_at_utc, revoked_at_utc FROM admin_sessions WHERE token_sha256 = ?",
                    (tok_hash,),
                ).fetchone()
            finally:
                conn.close()
        if row is None or row["revoked_at_utc"] is not None or row["expires_at_utc"] <= now_iso:
            return {"authenticated": False, "configured": configured, "username": None, "expires_at_utc": None}
        return {
            "authenticated": True,
            "configured": configured,
            "username": row["username"],
            "expires_at_utc": row["expires_at_utc"],
        }

    def require_session(self, request: Request) -> dict[str, Any]:
        info = self.get_session_info(request)
        if not info["authenticated"]:
            raise HTTPException(
                status_code=401,
                detail="Administrator authentication is required.",
            )
        # Lightweight CSRF guard when authenticating solely via cookie on state-changing HTTP methods
        has_bearer = request.headers.get("Authorization", "").strip().lower().startswith("bearer ")
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and not has_bearer:
            if request.headers.get("X-Admin-CSRF") != "1":
                raise HTTPException(
                    status_code=403,
                    detail="Missing X-Admin-CSRF protection header for cookie-authenticated mutation.",
                )
        return info

    def logout(self, request: Request, response: Response) -> dict[str, Any]:
        tok = self._extract_token(request)
        if tok:
            tok_hash = _hash_token(tok)
            now_iso = datetime.now(timezone.utc).isoformat()
            with self._lock:
                conn = self._connect()
                try:
                    conn.execute(
                        "UPDATE admin_sessions SET revoked_at_utc = ? WHERE token_sha256 = ? AND revoked_at_utc IS NULL",
                        (now_iso, tok_hash),
                    )
                    conn.commit()
                finally:
                    conn.close()
        response.delete_cookie(key=ADMIN_SESSION_COOKIE, path="/api/v1/admin")
        return {"authenticated": False, "configured": self.is_configured, "username": None, "expires_at_utc": None}
