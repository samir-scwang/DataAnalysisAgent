from __future__ import annotations

import json
import asyncio
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session_factory
from ..repositories.command_events import record_command_event
from .sandbox_env import resolve_workspace_sandbox


_EVENT_FILE_LOCKS: dict[str, threading.Lock] = {}
_EVENT_FILE_LOCKS_GUARD = threading.Lock()
COMMAND_EVENTS_FILENAME = "command_events.jsonl"


def _event_file_lock(workspace_dir: str) -> threading.Lock:
    key = str(resolve_workspace_sandbox(workspace_dir).meta_dir / COMMAND_EVENTS_FILENAME)
    with _EVENT_FILE_LOCKS_GUARD:
        lock = _EVENT_FILE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _EVENT_FILE_LOCKS[key] = lock
        return lock


@dataclass(frozen=True)
class StructuredCommandEvent:
    event_id: str
    event_type: str
    session_id: str
    workspace_id: str = ""
    user_id: str = ""
    command_text: str = ""
    command_kind: str = "python"
    cwd_relpath: str = ""
    interpreter_path: str = ""
    status: str = "pending"
    exit_code: int | None = None
    stdout_excerpt: str | None = None
    stderr_excerpt: str | None = None
    generated_file_relpath: str | None = None
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    finished_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def _event_log_path(workspace_dir: str) -> str:
    sandbox = resolve_workspace_sandbox(workspace_dir)
    return str(sandbox.meta_dir / COMMAND_EVENTS_FILENAME)


def append_workspace_command_event(
    workspace_dir: str,
    event: StructuredCommandEvent,
) -> StructuredCommandEvent:
    event_log_path = _event_log_path(workspace_dir)
    # keep the append logic deterministic and thread-safe inside one backend process.
    with _event_file_lock(workspace_dir):
        Path(event_log_path).parent.mkdir(parents=True, exist_ok=True)
        with open(event_log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
    return event


def create_workspace_command_event(
    *,
    event_type: str,
    session_id: str,
    workspace_id: str = "",
    user_id: str = "",
    command_text: str = "",
    command_kind: str = "python",
    cwd_relpath: str = "",
    interpreter_path: str = "",
    status: str = "pending",
    exit_code: int | None = None,
    stdout_excerpt: str | None = None,
    stderr_excerpt: str | None = None,
    generated_file_relpath: str | None = None,
    metadata: dict[str, Any] | None = None,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> StructuredCommandEvent:
    return StructuredCommandEvent(
        event_id=str(uuid4()),
        event_type=event_type,
        session_id=session_id,
        workspace_id=workspace_id,
        user_id=user_id,
        command_text=command_text,
        command_kind=command_kind,
        cwd_relpath=cwd_relpath,
        interpreter_path=interpreter_path,
        status=status,
        exit_code=exit_code,
        stdout_excerpt=stdout_excerpt,
        stderr_excerpt=stderr_excerpt,
        generated_file_relpath=generated_file_relpath,
        started_at=started_at or datetime.now(timezone.utc).isoformat(),
        finished_at=finished_at,
        metadata=metadata or {},
    )


def list_workspace_command_events(
    workspace_dir: str,
    *,
    session_id: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    path_obj = resolve_workspace_sandbox(workspace_dir).meta_dir / COMMAND_EVENTS_FILENAME
    if not path_obj.exists():
        return []

    events: list[dict[str, Any]] = []
    with _event_file_lock(workspace_dir):
        lines = path_obj.read_text(encoding="utf-8").splitlines()

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        if session_id and str(payload.get("session_id") or "") != session_id:
            continue
        events.append(payload)

    if limit > 0:
        return events[-limit:]
    return events


def render_command_event_summary(event: dict[str, Any]) -> str:
    event_type = str(event.get("event_type") or "command")
    command_text = str(event.get("command_text") or "").strip()
    status = str(event.get("status") or "").strip()
    exit_code = event.get("exit_code")
    summary = f"[{event_type}] {command_text}".strip()
    if status:
        summary += f" ({status}"
        if exit_code is not None:
            summary += f", exit={exit_code}"
        summary += ")"
    return summary


async def log_command_started(
    session: AsyncSession,
    *,
    user_id: str,
    workspace_id: str,
    session_id: str,
    command_text: str,
    command_kind: str,
    cwd_relpath: str = "",
    interpreter_path: str = "",
    metadata: dict[str, Any] | None = None,
):
    return await record_command_event(
        session,
        user_id=user_id,
        workspace_id=workspace_id,
        session_id=session_id,
        event_type="command_started",
        command_text=command_text,
        command_kind=command_kind,
        cwd_relpath=cwd_relpath,
        interpreter_path=interpreter_path,
        status="running",
        metadata=metadata,
        started_at=datetime.now(timezone.utc),
    )


async def log_command_finished(
    session: AsyncSession,
    *,
    user_id: str,
    workspace_id: str,
    session_id: str,
    command_text: str,
    command_kind: str,
    cwd_relpath: str = "",
    interpreter_path: str = "",
    status: str = "completed",
    exit_code: int | None = None,
    stdout_excerpt: str | None = None,
    stderr_excerpt: str | None = None,
    generated_file_relpath: str | None = None,
    metadata: dict[str, Any] | None = None,
):
    return await record_command_event(
        session,
        user_id=user_id,
        workspace_id=workspace_id,
        session_id=session_id,
        event_type="command_finished",
        command_text=command_text,
        command_kind=command_kind,
        cwd_relpath=cwd_relpath,
        interpreter_path=interpreter_path,
        status=status,
        exit_code=exit_code,
        stdout_excerpt=stdout_excerpt,
        stderr_excerpt=stderr_excerpt,
        generated_file_relpath=generated_file_relpath,
        metadata=metadata,
        started_at=datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
    )


async def _run_in_logged_session(factory_call):
    session_factory = get_session_factory()
    async with session_factory() as session:
        return await factory_call(session)


def persist_command_started_metadata(**kwargs) -> None:
    try:
        asyncio.run(_run_in_logged_session(lambda session: log_command_started(session, **kwargs)))
    except Exception:
        return


def persist_command_finished_metadata(**kwargs) -> None:
    try:
        asyncio.run(_run_in_logged_session(lambda session: log_command_finished(session, **kwargs)))
    except Exception:
        return
