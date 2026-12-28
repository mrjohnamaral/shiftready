"""Storage layer for ShiftReady.

The drill log is a single JSON file. Where it lives, in priority order:

1. ``SHIFTREADY_DATA_DIR`` environment variable (explicit override).
2. ``BOX_PATH`` environment variable -- on a Fly.io Sprite, the Box
   connector syncs a Box folder into the workspace; pointing BOX_PATH at
   that folder means every drill log and summary lands in Box with no
   extra code and no API keys.
3. ``box_path`` in ``config.json`` next to this file (same idea, set once).
4. Local fallback: ``<project>/data/`` beside the ``agent/`` folder.

The fallback is the graceful-degradation path: if the Box connector is
not configured, ShiftReady simply works locally. Nothing about the rest
of the agent changes either way -- it only ever sees a directory.
"""

import json
import os
from pathlib import Path

LOG_FILENAME = "drill_log.json"

_HERE = Path(__file__).resolve().parent
_PROJECT_ROOT = _HERE.parent


def resolve_data_dir() -> Path:
    """Return the directory that holds the drill log, creating it."""
    for env_name in ("SHIFTREADY_DATA_DIR", "BOX_PATH"):
        value = os.environ.get(env_name)
        if value:
            path = Path(value).expanduser()
            path.mkdir(parents=True, exist_ok=True)
            return path

    config_path = _HERE / "config.json"
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            config = {}
        box_path = config.get("box_path")
        if box_path:
            path = Path(box_path).expanduser()
            path.mkdir(parents=True, exist_ok=True)
            return path

    local = _PROJECT_ROOT / "data"
    local.mkdir(parents=True, exist_ok=True)
    return local


def using_connector() -> bool:
    """True when the log is being written to a connector-synced folder."""
    return bool(os.environ.get("BOX_PATH")) or (
        (_HERE / "config.json").exists()
        and bool(_read_config().get("box_path"))
    )


def _read_config() -> dict:
    try:
        return json.loads((_HERE / "config.json").read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def log_path(data_dir: Path) -> Path:
    return data_dir / LOG_FILENAME


def load_log(data_dir: Path) -> list:
    """Load the drill log (a list of entry dicts). Missing file = empty."""
    path = log_path(data_dir)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return data if isinstance(data, list) else []


def save_log(data_dir: Path, entries: list) -> Path:
    """Write the drill log and return the path written."""
    path = log_path(data_dir)
    path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    return path


def append_entry(data_dir: Path, entry: dict) -> Path:
    entries = load_log(data_dir)
    entries.append(entry)
    return save_log(data_dir, entries)
