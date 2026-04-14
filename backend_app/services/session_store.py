from __future__ import annotations

import json
import re
import time
from typing import Any
from uuid import uuid4

from redis.asyncio import Redis

from ..errors import AppError, map_exception
from ..settings import settings


WELCOME_MESSAGE = (
    "Hello! I'm DeepAnalyze-8B, your autonomous data science assistant. "
    "Upload your data and let's explore it together!"
)
DEFAULT_SESSION_NAME = "New Session"
SESSION_ID_PREFIX = "session"

_redis_client: Redis | None = None


def _redis() -> Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


def _key(*parts: str) -> str:
    prefix = settings.redis_prefix.rstrip(":")
    return ":".join([prefix, *parts])


def _sessions_zset_key() -> str:
    return _key("sessions")


def _session_meta_key(session_id: str) -> str:
    return _key("session", session_id, "meta")


def _session_messages_key(session_id: str) -> str:
    return _key("session", session_id, "messages")


def _now_ms() -> int:
    return int(time.time() * 1000)


def _new_session_id() -> str:
    return f"{SESSION_ID_PREFIX}_{_now_ms()}_{uuid4().hex[:8]}"


def _default_welcome_message() -> dict[str, Any]:
    return {
        "id": f"welcome-{uuid4().hex[:8]}",
        "content": WELCOME_MESSAGE,
        "sender": "ai",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
        "localOnly": True,
    }


def _safe_messages(messages: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in messages or []:
        if not isinstance(item, dict):
            continue
        normalized.append(
            {
                "id": str(item.get("id") or uuid4().hex),
                "content": str(item.get("content") or ""),
                "sender": "ai" if str(item.get("sender")) == "ai" else "user",
                "timestamp": str(item.get("timestamp") or time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())),
                "attachments": item.get("attachments") or None,
                "localOnly": bool(item.get("localOnly", False)),
            }
        )
    return normalized


def _first_user_message(messages: list[dict[str, Any]]) -> str:
    for message in messages:
        if str(message.get("sender") or "") != "user":
            continue
        content = str(message.get("content") or "").strip()
        if content:
            return content
    return ""


def _default_name_from_messages(messages: list[dict[str, Any]], fallback: str = DEFAULT_SESSION_NAME) -> str:
    source = _first_user_message(messages).replace("\n", " ").strip()
    if not source:
        return fallback
    source = " ".join(source.split())
    return source[:40] or fallback


def _json_dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _preview_text(content: str) -> str:
    text = re.sub(r"</?[A-Za-z]+>", " ", str(content or ""))
    text = " ".join(text.split())
    return text[:80]


async def _read_messages(session_id: str) -> list[dict[str, Any]]:
    raw = await _redis().get(_session_messages_key(session_id))
    if not raw:
        return []
    try:
        payload = json.loads(raw)
    except Exception:
        return []
    return _safe_messages(payload if isinstance(payload, list) else [])


async def _read_meta(session_id: str) -> dict[str, Any] | None:
    meta = await _redis().hgetall(_session_meta_key(session_id))
    if not meta:
        return None
    return meta


async def _build_session_summary(session_id: str, meta: dict[str, Any] | None = None) -> dict[str, Any] | None:
    meta = meta or await _read_meta(session_id)
    if not meta:
        return None
    messages = await _read_messages(session_id)
    last_message_preview = ""
    for item in reversed(messages):
        if item.get("localOnly"):
            continue
        content = str(item.get("content") or "").strip()
        if content:
            last_message_preview = _preview_text(content)
            break
    return {
        "id": meta.get("id", session_id),
        "name": meta.get("name", DEFAULT_SESSION_NAME),
        "created_at": meta.get("created_at", ""),
        "updated_at": meta.get("updated_at", ""),
        "message_count": len(messages),
        "last_message_preview": last_message_preview,
    }


async def list_sessions() -> list[dict[str, Any]]:
    try:
        session_ids = await _redis().zrevrange(_sessions_zset_key(), 0, -1)
        sessions: list[dict[str, Any]] = []
        for session_id in session_ids:
            session = await _build_session_summary(session_id)
            if session is not None:
                sessions.append(session)
        return sessions
    except Exception as exc:
        raise map_exception(exc, surface="sessions") from exc


async def create_session(name: str = "") -> dict[str, Any]:
    session_id = _new_session_id()
    now = _now_ms()
    session_name = (name or "").strip() or DEFAULT_SESSION_NAME
    welcome = [_default_welcome_message()]
    meta = {
        "id": session_id,
        "name": session_name,
        "created_at": str(now),
        "updated_at": str(now),
    }
    redis = _redis()
    try:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(_session_meta_key(session_id), mapping=meta)
            pipe.set(_session_messages_key(session_id), _json_dumps(welcome))
            pipe.zadd(_sessions_zset_key(), {session_id: now})
            await pipe.execute()
    except Exception as exc:
        raise map_exception(exc, surface="sessions", session_id=session_id) from exc
    return {
        "session": {
            "id": session_id,
            "name": session_name,
            "created_at": str(now),
            "updated_at": str(now),
            "message_count": len(welcome),
            "last_message_preview": "",
        },
        "messages": welcome,
    }


async def get_session_detail(session_id: str) -> dict[str, Any] | None:
    try:
        meta = await _read_meta(session_id)
        if not meta:
            return None
        messages = await _read_messages(session_id)
        return {
            "session": await _build_session_summary(session_id, meta),
            "messages": messages,
        }
    except Exception as exc:
        raise map_exception(exc, surface="sessions", session_id=session_id) from exc


async def rename_session(session_id: str, name: str) -> dict[str, Any] | None:
    try:
        meta = await _read_meta(session_id)
        if not meta:
            return None
        clean_name = (name or "").strip() or DEFAULT_SESSION_NAME
        now = _now_ms()
        redis = _redis()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.hset(
                _session_meta_key(session_id),
                mapping={"name": clean_name, "updated_at": str(now)},
            )
            pipe.zadd(_sessions_zset_key(), {session_id: now})
            await pipe.execute()
        updated_meta = await _read_meta(session_id)
        return await _build_session_summary(session_id, updated_meta)
    except Exception as exc:
        raise map_exception(exc, surface="sessions", session_id=session_id) from exc


async def save_session_messages(session_id: str, messages: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    try:
        meta = await _read_meta(session_id)
        if not meta:
            return None
        normalized = _safe_messages(messages)
        if not normalized:
            normalized = [_default_welcome_message()]
        current_name = str(meta.get("name") or DEFAULT_SESSION_NAME)
        auto_name = current_name
        if current_name == DEFAULT_SESSION_NAME:
            auto_name = _default_name_from_messages(normalized, current_name)
        now = _now_ms()
        redis = _redis()
        async with redis.pipeline(transaction=True) as pipe:
            pipe.set(_session_messages_key(session_id), _json_dumps(normalized))
            pipe.hset(_session_meta_key(session_id), mapping={"name": auto_name, "updated_at": str(now)})
            pipe.zadd(_sessions_zset_key(), {session_id: now})
            await pipe.execute()
        detail = await get_session_detail(session_id)
        return detail
    except Exception as exc:
        raise map_exception(exc, surface="sessions", session_id=session_id) from exc


async def delete_session(session_id: str) -> bool:
    try:
        redis = _redis()
        deleted = await redis.delete(_session_meta_key(session_id), _session_messages_key(session_id))
        await redis.zrem(_sessions_zset_key(), session_id)
        return bool(deleted)
    except Exception as exc:
        raise map_exception(exc, surface="sessions", session_id=session_id) from exc
