from __future__ import annotations

import os
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.engine.url import make_url


os.environ.setdefault("MPLBACKEND", "Agg")


def _load_demo_env() -> None:
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _get_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_list_env(name: str, default: list[str]) -> list[str]:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    if raw.startswith("["):
        try:
            payload = json.loads(raw)
            if isinstance(payload, list):
                return [str(item).strip() for item in payload if str(item).strip()]
        except json.JSONDecodeError:
            pass
    return [segment.strip() for segment in raw.split(",") if segment.strip()]


_load_demo_env()


CHINESE_MATPLOTLIB_BOOTSTRAP = """
import matplotlib.pyplot as plt
plt.rcParams['font.sans-serif'] = ['SimHei']
plt.rcParams['axes.unicode_minus'] = False
"""


PREVIEWABLE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".bmp",
    ".pdf",
    ".txt",
    ".doc",
    ".docx",
    ".csv",
    ".xlsx",
}


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


@dataclass(frozen=True)
class Settings:
    deployment: str = os.getenv("DEEPANALYZE_DEPLOYMENT", "development").strip().lower()
    api_base: str = os.getenv("DEEPANALYZE_API_BASE", "http://localhost:8000/v1")
    model_path: str = os.getenv("DEEPANALYZE_MODEL_PATH", "DeepAnalyze-8B")
    custom_api_base: str = os.getenv("DEEPANALYZE_CUSTOM_API_BASE", "").strip()
    custom_api_key: str = os.getenv("DEEPANALYZE_CUSTOM_API_KEY", "").strip()
    custom_model_path: str = os.getenv("DEEPANALYZE_CUSTOM_MODEL", "").strip()
    redis_url: str = os.getenv("DEEPANALYZE_REDIS_URL", "redis://localhost:6379/0").strip()
    redis_prefix: str = os.getenv("DEEPANALYZE_REDIS_PREFIX", "deepanalyze:chatv2").strip()
    workspace_base_dir: str = os.getenv("DEEPANALYZE_WORKSPACE_BASE", "workspace")
    http_server_host: str = os.getenv("DEEPANALYZE_FILE_SERVER_HOST", "localhost")
    http_server_port: int = _get_int_env("DEEPANALYZE_FILE_SERVER_PORT", 8100)
    backend_host: str = os.getenv("DEEPANALYZE_BACKEND_HOST", "0.0.0.0")
    backend_port: int = _get_int_env("DEEPANALYZE_BACKEND_PORT", 8200)
    execution_mode: str = os.getenv("DEEPANALYZE_EXECUTION_MODE", "local")
    execution_timeout_sec: int = _get_int_env("DEEPANALYZE_EXECUTION_TIMEOUT_SEC", 120)
    model_connect_timeout_sec: int = _get_int_env("DEEPANALYZE_MODEL_CONNECT_TIMEOUT_SEC", 10)
    model_write_timeout_sec: int = _get_int_env("DEEPANALYZE_MODEL_WRITE_TIMEOUT_SEC", 30)
    docker_image: str = os.getenv("DEEPANALYZE_DOCKER_IMAGE", "deepanalyze-chat-exec:latest")
    docker_container_name: str = os.getenv(
        "DEEPANALYZE_DOCKER_CONTAINER_NAME",
        "deepanalyze-chat-exec",
    )
    docker_session_idle_ttl_sec: int = _get_int_env(
        "DEEPANALYZE_DOCKER_SESSION_IDLE_TTL_SEC",
        1800,
    )
    docker_workspace_dir: str = os.getenv("DEEPANALYZE_DOCKER_WORKSPACE_DIR", "/workspace")
    docker_python_bin: str = os.getenv("DEEPANALYZE_DOCKER_PYTHON_BIN", "python")
    docker_stop_on_shutdown: bool = _get_bool_env(
        "DEEPANALYZE_DOCKER_STOP_ON_SHUTDOWN",
        True,
    )
    pdf_cjk_mainfont: str = os.getenv("DEEPANALYZE_PDF_CJK_MAINFONT", "").strip()
    pdf_auto_download_pandoc: bool = _get_bool_env(
        "DEEPANALYZE_PDF_AUTO_DOWNLOAD_PANDOC",
        True,
    )
    pdf_pandoc_cache_dir: str = os.getenv(
        "DEEPANALYZE_PDF_PANDOC_CACHE_DIR",
        "",
    ).strip()
    mysql_url: str = os.getenv("DEEPANALYZE_MYSQL_URL", "").strip()
    jwt_secret: str = os.getenv("DEEPANALYZE_JWT_SECRET", "").strip()
    jwt_issuer: str = os.getenv("DEEPANALYZE_JWT_ISSUER", "deepanalyze-chat-v2").strip()
    jwt_access_ttl_seconds: int = _get_int_env("DEEPANALYZE_JWT_ACCESS_TTL_SECONDS", 28800)
    cors_origins: list[str] = field(
        default_factory=lambda: _get_list_env(
            "DEEPANALYZE_CORS_ORIGINS",
            ["http://localhost:4000"],
        )
    )
    auth_register_rate_limit_count: int = _get_int_env(
        "DEEPANALYZE_AUTH_REGISTER_RATE_LIMIT_COUNT",
        5,
    )
    auth_register_rate_limit_window_sec: int = _get_int_env(
        "DEEPANALYZE_AUTH_REGISTER_RATE_LIMIT_WINDOW_SEC",
        900,
    )
    auth_login_rate_limit_count: int = _get_int_env(
        "DEEPANALYZE_AUTH_LOGIN_RATE_LIMIT_COUNT",
        10,
    )
    auth_login_rate_limit_window_sec: int = _get_int_env(
        "DEEPANALYZE_AUTH_LOGIN_RATE_LIMIT_WINDOW_SEC",
        900,
    )
    # Monorepo root (directory that contains `backend_app/`). Used for shared Python venv.
    project_root_dir: str = field(
        default_factory=lambda: (os.getenv("DEEPANALYZE_PROJECT_ROOT") or "").strip()
    )
    # Shared venv root (folder with pyvenv.cfg, containing bin/ or Scripts/). All workspaces use this interpreter.
    shared_venv_dir: str = field(
        default_factory=lambda: (os.getenv("DEEPANALYZE_SHARED_VENV") or "").strip()
    )
    # After ModuleNotFoundError, run pip install into the shared venv and retry (local execution only).
    auto_pip_install_on_import_error: bool = field(
        default_factory=lambda: _get_bool_env("DEEPANALYZE_AUTO_PIP_IMPORT", True)
    )
    auto_pip_install_max_rounds: int = field(
        default_factory=lambda: _get_int_env("DEEPANALYZE_AUTO_PIP_MAX_ROUNDS", 3)
    )

    @property
    def resolved_project_root(self) -> Path:
        if self.project_root_dir:
            return Path(self.project_root_dir).expanduser().resolve()
        return Path(__file__).resolve().parent.parent

    @property
    def resolved_shared_venv_root(self) -> Path:
        if self.shared_venv_dir:
            return Path(self.shared_venv_dir).expanduser().resolve()
        default = self.resolved_project_root / ".venv"
        if default.exists():
            return default
        exe = Path(sys.executable).resolve()
        if exe.parent.name in ("bin", "Scripts") and (exe.parent.parent / "pyvenv.cfg").exists():
            return exe.parent.parent
        return default

    # ---- Agent (migration scaffold; no business logic wired yet) ----
    agent_enabled: bool = _get_bool_env("DEEPANALYZE_AGENT_ENABLED", False)
    agent_provider: str = os.getenv("DEEPANALYZE_AGENT_PROVIDER", "langgraph").strip().lower()
    agent_graph_id: str = os.getenv("DEEPANALYZE_AGENT_GRAPH_ID", "default").strip()
    agent_streaming_mode: str = os.getenv("DEEPANALYZE_AGENT_STREAMING_MODE", "events").strip().lower()
    agent_checkpoint_backend: str = os.getenv(
        "DEEPANALYZE_AGENT_CHECKPOINT_BACKEND",
        "sqlite",
    ).strip().lower()
    agent_sqlite_checkpoint_path: str = os.getenv(
        "DEEPANALYZE_AGENT_SQLITE_CHECKPOINT_PATH",
        "workspace/agent_checkpoints.sqlite3",
    ).strip()
    agent_redis_checkpoint_url: str = os.getenv(
        "DEEPANALYZE_AGENT_REDIS_CHECKPOINT_URL",
        "",
    ).strip()
    agent_default_timeout_sec: int = _get_int_env("DEEPANALYZE_AGENT_DEFAULT_TIMEOUT_SEC", 120)

    @property
    def file_server_base(self) -> str:
        return f"http://{self.http_server_host}:{self.http_server_port}"

    @property
    def use_docker_execution(self) -> bool:
        return self.execution_mode.strip().lower() == "docker"

    @property
    def auth_enabled(self) -> bool:
        return bool(self.mysql_url)


settings = Settings()


def validate_runtime_settings(active: Settings) -> None:
    deployment = (active.deployment or "").strip().lower()
    if deployment not in {"development", "production"}:
        raise RuntimeError(
            "Invalid DEEPANALYZE_DEPLOYMENT. Expected 'development' or 'production'."
        )

    if deployment != "production":
        return

    if active.auth_enabled:
        try:
            url = make_url(active.mysql_url)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("Invalid DEEPANALYZE_MYSQL_URL") from exc

        username = (url.username or "").strip()
        password = (url.password or "").strip()
        if username == "deepanalyze" and password == "deepanalyze":
            raise RuntimeError(
                "In production, default database credentials are not allowed. "
                "Please change DEEPANALYZE_MYSQL_URL."
            )

    jwt_secret = (active.jwt_secret or "").strip()
    if not jwt_secret or jwt_secret == "replace-with-at-least-32-random-characters":
        raise RuntimeError(
            "In production, DEEPANALYZE_JWT_SECRET must be set to a strong random value."
        )
