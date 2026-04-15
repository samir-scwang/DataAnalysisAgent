from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import venv
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from ..errors import AppError
from ..settings import settings


_ENV_LOCKS: dict[str, threading.Lock] = {}
_ENV_LOCKS_GUARD = threading.Lock()
LOCK_FILENAME = "env.lock.json"
# Single process lock for all pip / shared venv mutations (all workspaces share one env).
_SHARED_ENV_LOCK_KEY = "shared_project_env"
_MISSING_MODULE_RE = re.compile(
    r"(?:ModuleNotFoundError|ImportError):\s*No module named\s*['\"]?([A-Za-z0-9_.-]+)['\"]?",
    re.MULTILINE,
)
# Import name -> PyPI distribution name (subset of common data-science imports).
_PIP_PACKAGE_ALIASES: dict[str, str] = {
    "sklearn": "scikit-learn",
    "cv2": "opencv-python",
    "PIL": "Pillow",
    "yaml": "pyyaml",
    "bs4": "beautifulsoup4",
}

SENSITIVE_ENV_KEYS = {
    "ANTHROPIC_API_KEY",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AZURE_OPENAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_API_KEY",
}
PASSTHROUGH_ENV_KEYS = {
    "COMSPEC",
    "HOME",
    "HOMEDRIVE",
    "HOMEPATH",
    "LANG",
    "LC_ALL",
    "PATH",
    "PATHEXT",
    "SYSTEMDRIVE",
    "SYSTEMROOT",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "WINDIR",
}


@dataclass(frozen=True)
class WorkspaceSandbox:
    workspace_root: Path
    sandbox_root: Path
    env_path: Path
    meta_dir: Path
    locks_dir: Path
    python_path: Path

    @property
    def pip_path(self) -> Path:
        return env_pip_path(self.env_path)


def get_env_lock(workspace_id: str) -> threading.Lock:
    with _ENV_LOCKS_GUARD:
        lock = _ENV_LOCKS.get(workspace_id)
        if lock is None:
            lock = threading.Lock()
            _ENV_LOCKS[workspace_id] = lock
        return lock


def resolve_workspace_sandbox(workspace_dir: str | Path) -> WorkspaceSandbox:
    workspace_root = Path(workspace_dir).resolve()
    sandbox_root = workspace_root / ".sandbox"
    meta_dir = sandbox_root / "meta"
    locks_dir = meta_dir / "locks"
    env_path = sandbox_root / "venv"
    meta_dir.mkdir(parents=True, exist_ok=True)
    locks_dir.mkdir(parents=True, exist_ok=True)
    return WorkspaceSandbox(
        workspace_root=workspace_root,
        sandbox_root=sandbox_root,
        env_path=env_path,
        meta_dir=meta_dir,
        locks_dir=locks_dir,
        python_path=env_python_path(env_path),
    )


def ensure_workspace_venv(env_path: Path) -> Path:
    env_path.parent.mkdir(parents=True, exist_ok=True)
    python_path = env_python_path(env_path)
    if python_path.exists():
        return python_path
    builder = venv.EnvBuilder(with_pip=True, clear=False, symlinks=False, upgrade=False)
    builder.create(str(env_path))
    return env_python_path(env_path)


def env_python_path(env_path: Path) -> Path:
    scripts_dir = "Scripts" if os.name == "nt" else "bin"
    return env_path / scripts_dir / ("python.exe" if os.name == "nt" else "python")


def env_pip_path(env_path: Path) -> Path:
    scripts_dir = "Scripts" if os.name == "nt" else "bin"
    return env_path / scripts_dir / ("pip.exe" if os.name == "nt" else "pip")


def resolve_shared_venv_python() -> Path:
    """Python interpreter for code execution and pip — shared project venv, not per-workspace."""
    return ensure_workspace_venv(Path(settings.resolved_shared_venv_root))


def resolve_workspace_python(workspace_dir: str | Path) -> Path:
    _ = workspace_dir  # execution cwd is still workspace-specific; interpreter is shared
    return resolve_shared_venv_python()


def parse_missing_pip_module(text: str) -> str | None:
    """First missing module name from Traceback / ImportError / ModuleNotFoundError text."""
    if not text:
        return None
    match = _MISSING_MODULE_RE.search(text)
    if not match:
        return None
    return match.group(1).strip()


def is_safe_pip_package_token(name: str) -> bool:
    if not name or len(name) > 120:
        return False
    if ".." in name or name.startswith(("-", "@")):
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9_.-]+", name))


def normalize_pip_package_name(import_or_dist_name: str) -> str:
    """Map common import names to PyPI package names; otherwise return input (or top-level segment)."""
    raw = import_or_dist_name.strip()
    if not raw:
        return raw
    head = raw.split(".", 1)[0].strip()
    if head in _PIP_PACKAGE_ALIASES:
        return _PIP_PACKAGE_ALIASES[head]
    return head


def build_sandbox_env(python_path: Path, *, base_env: dict[str, str] | None = None) -> dict[str, str]:
    source_env = base_env or os.environ
    env = {
        key: value
        for key, value in source_env.items()
        if key in PASSTHROUGH_ENV_KEYS and value
    }
    scripts_dir = str(python_path.parent)
    env["PATH"] = scripts_dir + os.pathsep + env.get("PATH", "")
    for key in SENSITIVE_ENV_KEYS:
        env.pop(key, None)
    env.setdefault("MPLBACKEND", "Agg")
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.pop("DISPLAY", None)
    env["VIRTUAL_ENV"] = str(python_path.parent.parent)
    return env


def _shared_env_mutation_lock_path() -> Path:
    meta = settings.resolved_project_root / ".deepanalyze"
    meta.mkdir(parents=True, exist_ok=True)
    return meta / LOCK_FILENAME


@contextmanager
def acquire_env_mutation_lock(
    *,
    workspace_dir: str | Path,
    workspace_id: str,
    session_id: str = "default",
    reason: str = "environment mutation",
) -> Iterator[Path]:
    _ = workspace_dir
    _clear_stale_env_lock_file_at(_shared_env_mutation_lock_path())
    lock = get_env_lock(_SHARED_ENV_LOCK_KEY)
    acquired = lock.acquire(blocking=False)
    if not acquired:
        raise AppError(
            code="WORKSPACE_ENV_BUSY",
            message="Shared project environment is busy.",
            hint="Another request is installing packages into the shared venv. Please retry shortly.",
            status_code=409,
            retryable=True,
            details={"workspace_id": workspace_id, "session_id": session_id},
        )

    lock_path = _shared_env_mutation_lock_path()
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(
            json.dumps(
                {
                    "workspace_id": workspace_id,
                    "session_id": session_id,
                    "reason": reason,
                    "locked_at": datetime.now(timezone.utc).isoformat(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        yield lock_path
    finally:
        try:
            lock_path.unlink(missing_ok=True)
        finally:
            lock.release()


def _clear_stale_env_lock_file_at(lock_path: Path, *, max_age_sec: float = 900) -> None:
    """Remove on-disk lock file left behind by crashed processes (best-effort)."""
    if not lock_path.exists():
        return
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
        locked_at = payload.get("locked_at") if isinstance(payload, dict) else None
        if not locked_at:
            lock_path.unlink(missing_ok=True)
            return
        ts = datetime.fromisoformat(str(locked_at).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - ts).total_seconds()
        if age > max_age_sec:
            lock_path.unlink(missing_ok=True)
    except Exception:
        lock_path.unlink(missing_ok=True)


def read_env_mutation_lock(workspace_dir: str | Path | None = None) -> dict[str, str] | None:
    _ = workspace_dir
    lock_path = _shared_env_mutation_lock_path()
    if not lock_path.exists():
        return None
    try:
        payload = json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def run_pip_install(
    *,
    workspace_dir: str | Path,
    workspace_id: str,
    packages: list[str],
    timeout_sec: int = 300,
    session_id: str = "default",
) -> subprocess.CompletedProcess[str]:
    sandbox = resolve_workspace_sandbox(workspace_dir)
    with acquire_env_mutation_lock(
        workspace_dir=workspace_dir,
        workspace_id=workspace_id,
        session_id=session_id,
        reason="pip install",
    ):
        from .command_history import append_workspace_command_event, create_workspace_command_event

        python_path = resolve_shared_venv_python()
        env = build_sandbox_env(python_path)
        command = [str(python_path), "-m", "pip", "install", *packages]
        command_text = " ".join(command[2:])
        append_workspace_command_event(
            str(sandbox.workspace_root),
            create_workspace_command_event(
                event_type="pip_install_started",
                session_id=session_id,
                workspace_id=workspace_id,
                command_text=command_text,
                command_kind="pip",
                cwd_relpath=".",
                interpreter_path=str(python_path),
                status="running",
                metadata={"packages": packages},
            ),
        )
        completed = subprocess.run(
            cwd=str(sandbox.workspace_root),
            args=command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            env=env,
        )
        append_workspace_command_event(
            str(sandbox.workspace_root),
            create_workspace_command_event(
                event_type="pip_install_finished",
                session_id=session_id,
                workspace_id=workspace_id,
                command_text=command_text,
                command_kind="pip",
                cwd_relpath=".",
                interpreter_path=str(python_path),
                status="completed" if completed.returncode == 0 else "failed",
                exit_code=completed.returncode,
                stdout_excerpt=completed.stdout[:4000] if completed.stdout else None,
                stderr_excerpt=completed.stderr[:4000] if completed.stderr else None,
                finished_at=datetime.now(timezone.utc).isoformat(),
                metadata={"packages": packages},
            ),
        )
        return completed
