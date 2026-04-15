from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from fastapi import HTTPException, Request

from ..agent.factory import create_chat_agent
from ..agent.streaming import iter_agent_stream_v2_events, iter_legacy_text_deltas
from ..auth.exceptions import AuthAPIError
from ..db import get_session_factory
from ..repositories.users import get_user_by_user_id
from ..settings import settings
from .jwt_service import decode_access_token
from .runtime_context import RuntimeContext, build_runtime_context
from .workspace_access import resolve_workspace_and_session


STRUCTURED_TAG_RE = re.compile(r"^\s*<(Analyze|Understand|Code|Execute|Answer|File)>")


def _get_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off"}:
            return False
    return None


def is_agent_chat_enabled(payload: dict[str, Any] | None, active_settings=settings) -> bool:
    body = payload or {}
    for key in ("agent_enabled", "use_agent"):
        parsed = _get_bool(body.get(key))
        if parsed is not None:
            return parsed
    return bool(active_settings.agent_enabled)


def _extract_bearer_token(request: Request) -> str | None:
    header = str(request.headers.get("authorization") or "").strip()
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


async def resolve_agent_runtime_context_for_chat(
    request: Request,
    payload: dict[str, Any] | None,
) -> RuntimeContext | None:
    body = payload or {}
    if not is_agent_chat_enabled(body):
        return None
    if not settings.auth_enabled:
        return None

    token = _extract_bearer_token(request)
    if not token:
        return None

    session_id = str(body.get("session_id") or "default").strip() or "default"
    workspace_id = str(body.get("workspace_id") or "").strip() or None
    strict_workspace_binding = workspace_id is not None

    if session_id == "default":
        if strict_workspace_binding:
            raise HTTPException(status_code=400, detail="session_id is required for workspace-bound agent chat")
        return None

    claims = decode_access_token(token)
    session_factory = get_session_factory()
    async with session_factory() as db_session:
        user = await get_user_by_user_id(db_session, str(claims["sub"]))
        if user is None or user.status != "active":
            raise AuthAPIError(
                status_code=401,
                code="token_invalid",
                message="Token subject is not valid",
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            workspace, session_meta = await resolve_workspace_and_session(
                db_session,
                workspace_id=workspace_id,
                session_id=session_id,
                user_id=user.user_id,
            )
        except HTTPException:
            if strict_workspace_binding:
                raise
            return None

    return build_runtime_context(
        workspace=workspace,
        session_meta=session_meta,
        runtime_payload=body,
    )


def _stringify_agent_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict):
                text = item.get("text")
                if text:
                    parts.append(str(text))
            elif item is not None:
                parts.append(str(item))
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def _extract_text_from_agent_result(result: Any) -> str:
    if isinstance(result, dict):
        messages = result.get("messages") or []
        if messages:
            last = messages[-1]
            if isinstance(last, dict):
                return _stringify_agent_content(last.get("content"))
            return _stringify_agent_content(getattr(last, "content", last))
    return _stringify_agent_content(result)


def _normalize_agent_output(text: str) -> str:
    stripped = str(text or "").strip()
    if not stripped:
        return ""
    if STRUCTURED_TAG_RE.match(stripped):
        return stripped
    return f"<Answer>\n{stripped}\n</Answer>\n"


def agent_stream(
    messages: list[dict[str, Any]],
    *,
    runtime_context: RuntimeContext,
) -> Iterable[str]:
    conversation = list(messages or [])
    if conversation and conversation[0].get("role") == "assistant":
        conversation = conversation[1:]

    agent = create_chat_agent(runtime_context)
    events = iter_agent_stream_v2_events(
        agent,
        input={"messages": conversation},
        config=runtime_context.to_langgraph_config(),
        subgraphs=True,
    )
    # Legacy downgrade path: only text deltas are yielded to the existing frontend.
    # The full `events` stream is still available to future richer UI plumbing.
    for delta in iter_legacy_text_deltas(events):
        yield delta
