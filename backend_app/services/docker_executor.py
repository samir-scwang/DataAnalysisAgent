from __future__ import annotations

import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..errors import AppError, map_exception
from ..settings import settings


MANAGED_LABEL_KEY = "deepanalyze.managed"
SESSION_LABEL_KEY = "deepanalyze.session"


@dataclass
class SessionContainerState:
    session_id: str
    container_name: str
    created_by_app: bool
    started_by_app: bool
    last_used_at: float


_DOCKER_LOCK = threading.Lock()
_SESSION_CONTAINERS: dict[str, SessionContainerState] = {}


def _run_docker_command(
    args: list[str],
    *,
    check: bool = True,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["docker", *args],
            check=check,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(
            "Docker CLI not found. Install Docker (or Docker Desktop) and ensure `docker` is in PATH."
        ) from exc
    except Exception as exc:
        raise map_exception(
            exc,
            surface="executor",
            docker_image=settings.docker_image,
        ) from exc


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _docker_preflight() -> None:
    if not settings.use_docker_execution:
        return

    # Verify Docker daemon connectivity early to avoid an opaque error chain later.
    completed = _run_docker_command(["info"], check=False, timeout=10)
    if completed.returncode != 0:
        details = ((completed.stderr or "") + "\n" + (completed.stdout or "")).strip()
        if details:
            details = "\n\n" + details
        raise RuntimeError(
            "Docker is enabled for execution but the Docker daemon is not reachable.\n\n"
            "Self-fix:\n"
            "- Start Docker Desktop (or the Docker daemon) and retry.\n"
            "- Verify with: `docker info`\n"
            f"{details}"
        )

    if _image_exists(settings.docker_image):
        return

    dockerfile_path = _repo_root() / "Dockerfile.exec"
    build_hint = f"docker build -t {settings.docker_image} -f Dockerfile.exec ."
    if dockerfile_path.exists():
        raise RuntimeError(
            "Docker image not found for docker execution.\n\n"
            "Self-fix (from repo root):\n"
            f"- `{build_hint}`\n\n"
            "Then restart the backend."
        )
    raise RuntimeError(
        "Docker image not found for docker execution.\n\n"
        "Self-fix:\n"
        f"- Build or pull the image: `{settings.docker_image}`\n\n"
        "Then restart the backend."
    )


def _workspace_root() -> Path:
    root = Path(settings.workspace_base_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _keepalive_command() -> list[str]:
    return ["sh", "-c", "while true; do sleep 3600; done"]


def _sanitize_session_id(session_id: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_.-]+", "-", (session_id or "default").strip())
    normalized = normalized.strip(".-") or "default"
    return normalized[:48]


def _container_name_for_session(session_id: str) -> str:
    prefix = settings.docker_container_name.strip() or "deepanalyze-chat-exec"
    suffix = _sanitize_session_id(session_id)
    return f"{prefix}-{suffix}"[:120]


def _container_exists(container_name: str) -> bool:
    completed = _run_docker_command(
        ["ps", "-a", "--filter", f"name=^{container_name}$", "--format", "{{.Names}}"],
        check=False,
    )
    return container_name in (completed.stdout or "").splitlines()


def _container_is_running(container_name: str) -> bool:
    completed = _run_docker_command(
        ["inspect", "-f", "{{.State.Running}}", container_name],
        check=False,
    )
    return (completed.returncode == 0) and (completed.stdout or "").strip().lower() == "true"


def _image_exists(image_name: str) -> bool:
    completed = _run_docker_command(
        ["image", "inspect", image_name],
        check=False,
        timeout=20,
    )
    return completed.returncode == 0


def _touch_container(session_id: str, container_name: str, *, created_by_app: bool, started_by_app: bool) -> None:
    state = _SESSION_CONTAINERS.get(session_id)
    now = time.time()
    if state is None:
        _SESSION_CONTAINERS[session_id] = SessionContainerState(
            session_id=session_id,
            container_name=container_name,
            created_by_app=created_by_app,
            started_by_app=started_by_app,
            last_used_at=now,
        )
        return
    state.last_used_at = now
    state.created_by_app = state.created_by_app or created_by_app
    state.started_by_app = state.started_by_app or started_by_app


def _remove_container(container_name: str, *, remove: bool) -> None:
    if _container_is_running(container_name):
        _run_docker_command(["stop", container_name], check=False, timeout=20)
    if remove:
        _run_docker_command(["rm", "-f", container_name], check=False, timeout=20)


def _cleanup_idle_session_containers(now: float | None = None) -> None:
    if not settings.use_docker_execution:
        return

    ttl = max(0, settings.docker_session_idle_ttl_sec)
    if ttl <= 0:
        return

    now = now or time.time()
    expired_sessions = [
        session_id
        for session_id, state in _SESSION_CONTAINERS.items()
        if now - state.last_used_at >= ttl
    ]
    for session_id in expired_sessions:
        state = _SESSION_CONTAINERS.pop(session_id, None)
        if state is None:
            continue
        _remove_container(state.container_name, remove=state.created_by_app)


def ensure_execution_backend_ready(session_id: str | None = None) -> None:
    if not settings.use_docker_execution:
        return

    _docker_preflight()

    if not session_id:
        return

    workspace_root = _workspace_root()
    container_name = _container_name_for_session(session_id)

    with _DOCKER_LOCK:
        _cleanup_idle_session_containers()

        if _container_is_running(container_name):
            _touch_container(
                session_id,
                container_name,
                created_by_app=False,
                started_by_app=False,
            )
            return

        if _container_exists(container_name):
            _run_docker_command(["start", container_name])
            _touch_container(
                session_id,
                container_name,
                created_by_app=False,
                started_by_app=True,
            )
            return

        if not _image_exists(settings.docker_image):
            raise AppError(
                code="DOCKER_IMAGE_MISSING",
                message="执行器不可用：Docker 镜像不存在。",
                hint=(
                    f"当前镜像：`{settings.docker_image}`。"
                    "请先拉取镜像（`docker pull ...`）或构建项目执行镜像（`docker build -t ... -f Dockerfile.exec .`），"
                    "然后重试。"
                ),
                status_code=503,
                retryable=False,
                details={"docker_image": settings.docker_image, "session_id": session_id},
            )

        _run_docker_command(
            [
                "run",
                "-d",
                "--name",
                container_name,
                "--label",
                f"{MANAGED_LABEL_KEY}=true",
                "--label",
                f"{SESSION_LABEL_KEY}={session_id}",
                "-v",
                f"{workspace_root}:{settings.docker_workspace_dir}",
                "-w",
                settings.docker_workspace_dir,
                settings.docker_image,
                *_keepalive_command(),
            ]
        )
        _touch_container(
            session_id,
            container_name,
            created_by_app=True,
            started_by_app=True,
        )


def shutdown_execution_backend() -> None:
    if not settings.use_docker_execution or not settings.docker_stop_on_shutdown:
        return

    with _DOCKER_LOCK:
        for session_id, state in list(_SESSION_CONTAINERS.items()):
            _remove_container(state.container_name, remove=state.created_by_app)
            _SESSION_CONTAINERS.pop(session_id, None)


def _resolve_container_workdir(workspace_dir: str) -> str:
    workspace_root = _workspace_root()
    exec_dir = Path(workspace_dir).resolve()
    relative_dir = exec_dir.relative_to(workspace_root)
    if str(relative_dir) in {"", "."}:
        return settings.docker_workspace_dir
    return str(PurePosixPath(settings.docker_workspace_dir) / relative_dir.as_posix())


def execute_python_in_docker(
    script_path: str,
    workspace_dir: str,
    timeout_sec: int,
    session_id: str,
) -> str:
    ensure_execution_backend_ready(session_id)
    container_name = _container_name_for_session(session_id)
    container_workdir = _resolve_container_workdir(workspace_dir)
    script_name = Path(script_path).name

    try:
        completed = _run_docker_command(
            [
                "exec",
                "-e",
                "MPLBACKEND=Agg",
                "-e",
                "QT_QPA_PLATFORM=offscreen",
                "-w",
                container_workdir,
                container_name,
                settings.docker_python_bin,
                script_name,
            ],
            timeout=timeout_sec,
        )
        with _DOCKER_LOCK:
            _touch_container(
                session_id,
                container_name,
                created_by_app=False,
                started_by_app=False,
            )
        return (completed.stdout or "") + (completed.stderr or "")
    except subprocess.TimeoutExpired:
        raise AppError(
            code="EXECUTION_TIMEOUT",
            message="代码执行超时。",
            hint=f"本次超时阈值为 {timeout_sec} 秒；请缩短代码运行时间或增大 `DEEPANALYZE_EXECUTION_TIMEOUT_SEC` 后重试。",
            status_code=504,
            retryable=True,
            details={"session_id": session_id, "timeout_sec": timeout_sec},
        )
    except subprocess.CalledProcessError as exc:
        raise map_exception(
            exc,
            surface="executor",
            session_id=session_id,
            docker_image=settings.docker_image,
        ) from exc
    except Exception as exc:
        raise map_exception(
            exc,
            surface="executor",
            session_id=session_id,
            docker_image=settings.docker_image,
        ) from exc
