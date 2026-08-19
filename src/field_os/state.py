"""Load / save JSON state files.

State files are human-readable. JSON is written with sorted keys and
2-space indent so diffs stay clean and anyone (the rep, their manager,
a reviewer) can open practices.json in a text editor.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from . import SCHEMA_VERSION


def _default_root() -> Path:
    # Assume CWD is the repo root (where pyproject.toml lives). If a caller
    # needs another root, it passes one in explicitly.
    return Path.cwd()


def state_dir(root: Path | None = None) -> Path:
    return (root or _default_root()) / "state"


def data_dir(root: Path | None = None) -> Path:
    return (root or _default_root()) / "data"


def ensure_dirs(root: Path | None = None) -> None:
    for sub in ("state", "data", "plans"):
        ((root or _default_root()) / sub).mkdir(parents=True, exist_ok=True)


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    text = path.read_text()
    if not text.strip():
        return default
    return json.loads(text)


def save_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False)
    path.write_text(text + "\n")


def load_practices(root: Path | None = None) -> list[dict[str, Any]]:
    return load_json(state_dir(root) / "practices.json", [])


def save_practices(practices: list[dict[str, Any]], root: Path | None = None) -> None:
    save_json(state_dir(root) / "practices.json", practices)


def load_promises(root: Path | None = None) -> list[dict[str, Any]]:
    return load_json(state_dir(root) / "promises.json", [])


def load_touches(root: Path | None = None) -> list[dict[str, Any]]:
    return load_json(state_dir(root) / "touches.json", [])


def write_version(
    root: Path | None = None,
    *,
    data_vintages: dict[str, str] | None = None,
) -> None:
    existing = load_json(state_dir(root) / "version.json", {})
    existing["schema_version"] = SCHEMA_VERSION
    existing["last_updated"] = date.today().isoformat()
    if data_vintages:
        vintages = existing.get("data_vintages", {})
        vintages.update(data_vintages)
        existing["data_vintages"] = vintages
    save_json(state_dir(root) / "version.json", existing)


def read_version(root: Path | None = None) -> dict[str, Any]:
    return load_json(state_dir(root) / "version.json", {})
