#!/usr/bin/env python3
"""Configure local RealityCheck Admin Portal PBKDF2 credentials (gitignored)."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

FULL_CODE_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = FULL_CODE_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.admin.auth import hash_password  # noqa: E402
from app.core.config import get_settings  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Configure hashed RealityCheck admin credentials cleanly.")
    parser.add_argument("--username", default="admin", help="Administrator username (default: admin)")
    parser.add_argument(
        "--password-env",
        default=None,
        help="Optional environment variable name holding the password (otherwise prompts interactively).",
    )
    parser.add_argument(
        "--print-env-only",
        action="store_true",
        help="Print REALITYCHECK_ADMIN_PASSWORD_HASH without writing local credentials file.",
    )
    args = parser.parse_args(argv)

    if args.password_env:
        pw = os.environ.get(args.password_env, "")
        if not pw:
            print(f"Environment variable {args.password_env!r} is empty or unset.", file=sys.stderr)
            return 2
    else:
        pw = getpass.getpass("Enter new RealityCheck admin password (>= 8 chars): ")
        confirm = getpass.getpass("Confirm admin password: ")
        if pw != confirm:
            print("Passwords do not match.", file=sys.stderr)
            return 1

    pw_hash = hash_password(pw)
    if args.print_env_only:
        print(f"REALITYCHECK_ADMIN_USERNAME={args.username}")
        print(f"REALITYCHECK_ADMIN_PASSWORD_HASH='{pw_hash}'")
        return 0

    cfg = get_settings()
    creds_path = cfg.admin_credentials_path
    creds_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "username": args.username.strip() or "admin",
        "password_hash": pw_hash,
    }
    creds_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.chmod(creds_path, 0o600)
    print(f"Stored PBKDF2-HMAC-SHA256 admin credentials for {payload['username']!r} -> {creds_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
