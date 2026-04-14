from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.command_event import CommandEvent


def _excerpt(text: str | None, max_len: int = 4000) -> str | None:
    if text is None:
        return None
    return text if len(text) <= max_len else f"{text[:max_len]}…"


async def record_command_event(
    session: AsyncSession,
    *,
    user_id: str,
    workspace_id: str,
    session_id: str,
    event_type: str,
    command_text: str,
    command_kind: str,
    cwd_relpath: str = "",
    interpreter_path: str = "",
    status: str = "pending",
    exit_code: int | None = None,
    stdout_excerpt: str | None = None,
    stderr_excerpt: str | None = None,
    generated_file_relpath: str | None = None,
    metadata: dict[str, Any] | None = None,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
) -> CommandEvent:
    event = CommandEvent(
        user_id=user_id,
        workspace_id=workspace_id,
        session_id=session_id,
        event_type=event_type,
        command_text=command_text,
        command_kind=command_kind,
        cwd_relpath=cwd_relpath,
        interpreter_path=interpreter_path,
        status=status,
        exit_code=exit_code,
        stdout_excerpt=_excerpt(stdout_excerpt),
        stderr_excerpt=_excerpt(stderr_excerpt),
        generated_file_relpath=generated_file_relpath,
        metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
        started_at=started_at or datetime.now(timezone.utc),
        finished_at=finished_at,
    )
    session.add(event)
    await session.commit()
    await session.refresh(event)
    return event


async def list_command_events_for_session(
    session: AsyncSession, *, user_id: str, workspace_id: str, session_id: str
) -> list[CommandEvent]:
    result = await session.execute(
        select(CommandEvent)
        .where(
            CommandEvent.user_id == user_id,
            CommandEvent.workspace_id == workspace_id,
            CommandEvent.session_id == session_id,
        )
        .order_by(CommandEvent.started_at.asc())
    )
    return list(result.scalars().all())
