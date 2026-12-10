"""Start, stop and watch a local ComfyUI process (when one is configured)."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import config
from .client import ComfyClient, ComfyError


class ServerError(Exception):
    pass


def _state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    path = Path(base) / "unire-comfy"
    path.mkdir(parents=True, exist_ok=True)
    return path


def pid_file() -> Path:
    return _state_dir() / "server.pid"


def log_file() -> Path:
    return _state_dir() / "server.log"


def _read_pid() -> int | None:
    try:
        return int(pid_file().read_text().strip())
    except (FileNotFoundError, ValueError):
        return None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def is_running() -> bool:
    pid = _read_pid()
    return pid is not None and _alive(pid)


def start(
    port: int = 8188, extra_args: list[str] | None = None, wait: float = 120.0
) -> int:
    root = config.comfy_path()
    if not root:
        raise ServerError(
            "no local ComfyUI configured: set one with "
            "`unire-comfy config set comfy_path /path/to/ComfyUI` "
            "(or COMFY_PATH). This only starts a ComfyUI installed on this machine."
        )
    root = Path(root).expanduser()
    main_py = root / "main.py"
    if not main_py.is_file():
        raise ServerError(f"{main_py} not found; is comfy_path correct?")
    if is_running():
        raise ServerError(f"ComfyUI already running (pid {_read_pid()})")
    command = [sys.executable, str(main_py), "--port", str(port)] + (extra_args or [])
    log = log_file()
    with open(log, "ab") as handle:
        process = subprocess.Popen(
            command,
            cwd=str(root),
            stdout=handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    pid_file().write_text(str(process.pid) + "\n")
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pid_file().unlink(missing_ok=True)
            raise ServerError(
                f"ComfyUI exited with code {process.returncode}; see {log}"
            )
        try:
            ComfyClient(f"http://127.0.0.1:{port}", timeout=2.0).system_stats()
            return process.pid
        except (ComfyError, OSError):
            time.sleep(1.0)
    pid_file().unlink(missing_ok=True)
    raise ServerError(f"ComfyUI did not come up within {wait}s; see {log}")


def stop(timeout: float = 15.0) -> bool:
    pid = _read_pid()
    if pid is None or not _alive(pid):
        pid_file().unlink(missing_ok=True)
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pid_file().unlink(missing_ok=True)
        return False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and _alive(pid):
        time.sleep(0.2)
    if _alive(pid):
        os.kill(pid, signal.SIGKILL)
    pid_file().unlink(missing_ok=True)
    return True
