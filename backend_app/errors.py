from __future__ import annotations

import os
import re
import socket
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx


@dataclass(frozen=True)
class AppError(Exception):
    code: str
    message: str
    hint: str | None = None
    status_code: int = 500
    retryable: bool = False
    details: dict[str, Any] | None = None
    cause: Exception | None = None

    def to_payload(self, *, request_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "error": {
                "code": self.code,
                "message": self.message,
                "retryable": self.retryable,
            }
        }
        if request_id:
            payload["error"]["request_id"] = request_id
        if self.hint:
            payload["error"]["hint"] = self.hint
        if self.details:
            payload["error"]["details"] = self.details
        return payload

    def with_details(self, **updates: Any) -> "AppError":
        merged = dict(self.details or {})
        for key, value in updates.items():
            if value is None:
                continue
            merged[key] = value
        return AppError(
            code=self.code,
            message=self.message,
            hint=self.hint,
            status_code=self.status_code,
            retryable=self.retryable,
            details=merged,
            cause=self.cause,
        )


def new_request_id() -> str:
    return uuid4().hex


def _exc_message(exc: Exception) -> str:
    try:
        text = str(exc).strip()
    except Exception:
        text = exc.__class__.__name__
    return text or exc.__class__.__name__


def _is_timeout_exc(exc: Exception) -> bool:
    return isinstance(
        exc,
        (
            TimeoutError,
            socket.timeout,
            httpx.TimeoutException,
        ),
    )


def _looks_like_docker_daemon_down(text: str) -> bool:
    t = (text or "").lower()
    return "cannot connect to the docker daemon" in t or "is the docker daemon running" in t


def _looks_like_image_missing(text: str) -> bool:
    t = (text or "").lower()
    patterns = [
        "no such image",
        "pull access denied",
        "manifest unknown",
        "not found",
    ]
    return any(p in t for p in patterns)


def _hint_for_missing_image(image: str) -> str:
    image = (image or "").strip() or "<image>"
    if re.search(r"deepanalyze|chat-exec", image, re.IGNORECASE):
        return (
            f"在项目根目录构建执行镜像后重试：`docker build -t {image} -f Dockerfile.exec .`，"
            "或将 `DEEPANALYZE_DOCKER_IMAGE` 改为已存在的镜像名。"
        )
    return f"请先拉取镜像后重试：`docker pull {image}`，或将 `DEEPANALYZE_DOCKER_IMAGE` 改为已存在的镜像名。"


def map_exception(
    exc: Exception,
    *,
    surface: str,
    session_id: str | None = None,
    provider: str | None = None,
    target: str | None = None,
    docker_image: str | None = None,
) -> AppError:
    # Preserve existing AppError
    if isinstance(exc, AppError):
        return exc

    msg = _exc_message(exc)

    # OpenAI SDK wraps httpx/socket errors
    if exc.__class__.__module__.startswith("openai"):
        if _is_timeout_exc(exc) or "timeout" in msg.lower():
            return AppError(
                code="MODEL_TIMEOUT" if surface == "chat" else "UPSTREAM_TIMEOUT",
                message="请求超时（模型服务响应过慢）。",
                hint="请稍后重试；如果持续发生，检查模型服务负载或增大超时配置。",
                status_code=504,
                retryable=True,
                details={
                    "surface": surface,
                    "session_id": session_id or "default",
                    "provider": provider or "",
                    "target": target or "",
                },
                cause=exc,
            )
        return AppError(
            code="MODEL_UNREACHABLE" if surface == "chat" else "UPSTREAM_UNREACHABLE",
            message="无法连接到模型服务。",
            hint="请检查服务是否运行、网络是否可达、以及 `api_base` 配置是否正确，然后重试。",
            status_code=502,
            retryable=True,
            details={
                "surface": surface,
                "session_id": session_id or "default",
                "provider": provider or "",
                "target": target or "",
            },
            cause=exc,
        )

    # Redis
    if exc.__class__.__module__.startswith("redis"):
        return AppError(
            code="REDIS_UNAVAILABLE",
            message="会话服务暂时不可用（Redis 连接失败）。",
            hint="请检查 Redis 是否启动、`DEEPANALYZE_REDIS_URL` 是否正确，并重试。",
            status_code=503,
            retryable=True,
            details={
                "surface": surface,
                "session_id": session_id or "default",
                "redis_url": os.getenv("DEEPANALYZE_REDIS_URL", ""),
            },
            cause=exc,
        )

    # Model / upstream network
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        code = "MODEL_UPSTREAM_ERROR" if surface == "chat" else "UPSTREAM_ERROR"
        hint = "请检查模型服务地址/鉴权是否正确，并重试。"
        if status in {401, 403}:
            hint = "鉴权失败：请检查 API Key 是否正确，或是否有访问权限。"
        elif status == 404:
            hint = "接口或模型不存在：请检查 `api_base`/路由，以及模型名是否正确。"
        elif status in {429, 503}:
            hint = "服务繁忙或限流：请稍后重试，或降低并发/请求频率。"
        return AppError(
            code=code,
            message="模型服务返回错误响应。",
            hint=hint,
            status_code=502,
            retryable=status in {429, 500, 502, 503, 504},
            details={
                "surface": surface,
                "session_id": session_id or "default",
                "provider": provider or "",
                "target": target or "",
                "http_status": status,
            },
            cause=exc,
        )

    if isinstance(exc, httpx.HTTPError):
        if _is_timeout_exc(exc):
            return AppError(
                code="MODEL_TIMEOUT" if surface == "chat" else "UPSTREAM_TIMEOUT",
                message="请求超时（上游服务响应过慢）。",
                hint="请稍后重试；如果持续发生，检查模型服务负载或增大超时配置。",
                status_code=504,
                retryable=True,
                details={
                    "surface": surface,
                    "session_id": session_id or "default",
                    "provider": provider or "",
                    "target": target or "",
                },
                cause=exc,
            )
        return AppError(
            code="MODEL_UNREACHABLE" if surface == "chat" else "UPSTREAM_UNREACHABLE",
            message="无法连接到上游服务。",
            hint="请检查服务是否运行、网络是否可达、以及 `api_base` 配置是否正确，然后重试。",
            status_code=502,
            retryable=True,
            details={
                "surface": surface,
                "session_id": session_id or "default",
                "provider": provider or "",
                "target": target or "",
            },
            cause=exc,
        )

    # Docker / executor
    if isinstance(exc, FileNotFoundError) and (exc.filename or "").lower() in {"docker", "docker.exe"}:
        return AppError(
            code="DOCKER_NOT_INSTALLED",
            message="执行器不可用：未找到 Docker。",
            hint="请安装 Docker Desktop 并确保 `docker` 命令可用，然后重试；或将 `DEEPANALYZE_EXECUTION_MODE=local` 使用本地执行。",
            status_code=503,
            retryable=False,
            details={"surface": surface, "session_id": session_id or "default"},
            cause=exc,
        )

    if isinstance(exc, TimeoutError) or _is_timeout_exc(exc):
        return AppError(
            code="EXECUTION_TIMEOUT" if surface == "executor" else "TIMEOUT",
            message="操作超时。",
            hint="请重试；如持续发生，尝试缩小输入/降低并发，或增大超时配置。",
            status_code=504,
            retryable=True,
            details={"surface": surface, "session_id": session_id or "default"},
            cause=exc,
        )

    # Heuristics for docker daemon/image errors when wrapped in RuntimeError/CalledProcessError
    lowered = msg.lower()
    if _looks_like_docker_daemon_down(lowered):
        return AppError(
            code="DOCKER_DAEMON_UNAVAILABLE",
            message="执行器不可用：无法连接到 Docker 守护进程。",
            hint="请启动 Docker Desktop（或 Linux 上启动 docker 服务）后重试。",
            status_code=503,
            retryable=True,
            details={"surface": surface, "session_id": session_id or "default"},
            cause=exc,
        )

    if docker_image and _looks_like_image_missing(lowered):
        return AppError(
            code="DOCKER_IMAGE_MISSING",
            message="执行器不可用：Docker 镜像不存在。",
            hint=_hint_for_missing_image(docker_image),
            status_code=503,
            retryable=False,
            details={
                "surface": surface,
                "session_id": session_id or "default",
                "docker_image": docker_image,
            },
            cause=exc,
        )

    # Default
    return AppError(
        code="INTERNAL_ERROR",
        message="服务内部错误。",
        hint="请查看后端日志（带 request_id）定位原因；也可以重试一次。",
        status_code=500,
        retryable=False,
        details={
            "surface": surface,
            "session_id": session_id or "default",
            "provider": provider or "",
            "target": target or "",
        },
        cause=exc,
    )


def format_user_stream_error(err: AppError) -> str:
    request_id = ""
    if err.details and err.details.get("request_id"):
        request_id = str(err.details["request_id"])
    rid_line = f"\nrequest_id: {request_id}" if request_id else ""
    hint_line = f"\n可操作建议：{err.hint}" if err.hint else ""
    return (
        "\n<Answer>\n"
        f"请求失败（{err.code}）：{err.message}"
        f"{hint_line}"
        f"{rid_line}"
        "\n</Answer>\n"
    )

