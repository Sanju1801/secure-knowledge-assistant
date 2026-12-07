"""Generate one API key per team and store only their SHA-256 hashes in .env.

Raw keys are printed once so the operator can save them in a password manager.
They are never written to disk. Run from anywhere:

    python scripts/generate_api_keys.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
import sys
from pathlib import Path

TEAMS = ("general", "hr", "finance")
ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
SETTING = "API_KEY_HASHES_JSON"


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def find_setting_block(lines: list[str]) -> tuple[int, int] | None:
    """Return the [start, end) range of the setting, including indented continuation lines."""
    for start, line in enumerate(lines):
        if line.startswith(f"{SETTING}="):
            end = start + 1
            while end < len(lines) and lines[end][:1].isspace():
                end += 1
            return start, end
    return None


def read_existing_hashes(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    block = find_setting_block(lines)
    if block is None:
        return {}
    start, end = block
    raw = "".join(lines[start:end]).split("=", 1)[1].strip()
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        # A malformed value cannot authenticate anyone, so it is safe to replace.
        return {}


def write_setting(path: Path, value: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    new_line = f"{SETTING}={value}"
    block = find_setting_block(lines)
    if block is None:
        lines.append(new_line)
    else:
        start, end = block
        lines[start:end] = [new_line]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace existing hashes; previously issued keys will stop working",
    )
    args = parser.parse_args()

    if not ENV_FILE.exists():
        print("Missing .env. Create it first: Copy-Item .env.example .env", file=sys.stderr)
        return 1
    if read_existing_hashes(ENV_FILE) and not args.force:
        print(
            f"{SETTING} already contains keys. Re-run with --force to replace them.",
            file=sys.stderr,
        )
        return 1

    hashes: dict[str, str] = {}
    print("Save these raw keys in your password manager now. They are shown only once.\n")
    for team in TEAMS:
        raw_key = secrets.token_urlsafe(32)
        hashes[hash_key(raw_key)] = team
        print(f"{team}: {raw_key}")

    write_setting(ENV_FILE, json.dumps(hashes, separators=(",", ":")))
    print("\nWrote key hashes to .env.")
    print("Apply them with: docker compose up -d --force-recreate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
