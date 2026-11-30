"""Persistence for config.json and .env, shared by the CLI and the menu.

Both entry points write through these helpers so backups, atomic replacement and
comment preservation behave identically no matter how a change is made.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PACKAGE_DIR = Path(__file__).parent
CONFIG_PATH = PACKAGE_DIR / "config.json"
ENV_PATH = PACKAGE_DIR / ".env"
DEFAULT_BASE_URL = "https://xsite.singaporetech.edu.sg"


def load_config(path: Path = CONFIG_PATH) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_config(config: dict, path: Path = CONFIG_PATH) -> None:
    """Write config.json atomically, keeping the previous file as a .bak."""
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(config, indent=4, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_env(path: Path = ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def write_env(updates: dict[str, str], path: Path = ENV_PATH) -> None:
    """Update keys in .env in place, preserving comments and ordering."""
    lines = (
        path.read_text(encoding="utf-8").splitlines()
        if path.exists()
        else ["# D2L Brightspace credentials"]
    )
    remaining = dict(updates)
    result = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                result.append(f"{key}={remaining.pop(key)}")
                continue
        result.append(line)
    for key, value in remaining.items():
        result.append(f"{key}={value}")
    path.write_text("\n".join(result).rstrip("\n") + "\n", encoding="utf-8")


def validate_url(url: str) -> str | None:
    """Return a human-readable problem with the URL, or None if it looks valid."""
    if not url:
        return "A D2L LTI URL is required"
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return "URL must start with http:// or https://"
    org_units = parse_qs(parsed.query).get("ou", [])
    if not org_units or not org_units[0].isdigit():
        return "URL is missing a numeric 'ou=' course id (use the D2L LTI quickLink URL)"
    return None
