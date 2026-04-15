from __future__ import annotations

import json
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.session_state_snapshot import SessionStateSnapshot


async def record_session_state_snapshot(
    session: AsyncSession,
    *,
    user_id: str,
    workspace_id: str,
    session_id: str,
    source: str,
    payload: dict[str, Any],
    message_count: int,
) -> SessionStateSnapshot:
    snapshot = SessionStateSnapshot(
        user_id=user_id,
        workspace_id=workspace_id,
        session_id=session_id,
        source=source,
        message_count=message_count,
        payload_json=json.dumps(payload, ensure_ascii=False),
    )
    session.add(snapshot)
    await session.commit()
    await session.refresh(snapshot)
    return snapshot

