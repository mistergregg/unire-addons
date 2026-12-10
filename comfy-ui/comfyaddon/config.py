"""Where unire-comfy finds ComfyUI and how it stores its own settings."""

import json
import os
from pathlib import Path

DEFAULT_URL = "http://127.0.0.1:8188"
DEFAULT_TIMEOUT = 30


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "unire-comfy" / "config.json"


def load() -> dict:
    path = config_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save(data: dict) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(tmp, path)


def url(explicit: str | None = None) -> str:
    """Precedence: --url flag, COMFY_URL env, config file, default."""
    if explicit:
        return explicit.rstrip("/")
    env = os.environ.get("COMFY_URL")
    if env:
        return env.rstrip("/")
    stored = load().get("url")
    if stored:
        return str(stored).rstrip("/")
    return DEFAULT_URL


def timeout(explicit: float | None = None) -> float:
    if explicit is not None:
        return float(explicit)
    env = os.environ.get("COMFY_TIMEOUT")
    if env:
        try:
            return float(env)
        except ValueError:
            pass
    stored = load().get("timeout")
    if stored:
        try:
            return float(stored)
        except (TypeError, ValueError):
            pass
    return float(DEFAULT_TIMEOUT)


def comfy_path() -> str | None:
    """Local ComfyUI install directory (contains main.py), for start/stop."""
    env = os.environ.get("COMFY_PATH")
    if env:
        return env
    stored = load().get("comfy_path")
    return str(stored) if stored else None


def workflows_dir(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("COMFY_WORKFLOWS")
    if env:
        return Path(env).expanduser()
    stored = load().get("workflows_dir")
    if stored:
        return Path(str(stored)).expanduser()
    bundled = Path(__file__).resolve().parent.parent / "workflows"
    user = config_path().parent / "workflows"
    return user if user.is_dir() else bundled


def runs_dir(explicit: str | None = None) -> Path:
    """Where the JSON of every workflow that was run is kept."""
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("COMFY_RUNS")
    if env:
        return Path(env).expanduser()
    stored = load().get("runs_dir")
    if stored:
        return Path(str(stored)).expanduser()
    return config_path().parent / "runs"
