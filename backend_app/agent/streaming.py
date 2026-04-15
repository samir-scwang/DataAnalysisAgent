from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Literal, TypedDict, cast


StreamingMode = Literal["events", "messages", "none"]


@dataclass(frozen=True)
class StreamingConfig:
    mode: StreamingMode = "events"


StreamV2Type = Literal["updates", "messages", "custom"]


class StreamV2Chunk(TypedDict, total=False):
    type: StreamV2Type
    ns: tuple[str, ...]
    data: Any


@dataclass(frozen=True)
class StreamEvent:
    """
    Backend-internal normalized event model.

    Retains ns/subgraph boundaries and enough raw payload to support richer UI,
    while still allowing a downgrade path to the legacy text-only stream.
    """

    type: StreamV2Type
    ns: tuple[str, ...]
    at: str  # RFC3339
    payload: dict[str, Any]
    raw: Any | None = None


def _rfc3339_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_jsonable(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except TypeError:
        return repr(value)


def _message_role(message: Any) -> str:
    role = getattr(message, "type", None) or getattr(message, "role", None)
    if role:
        return str(role)
    name = type(message).__name__.lower()
    if "human" in name:
        return "human"
    if "ai" in name:
        return "ai"
    if "tool" in name:
        return "tool"
    if "system" in name:
        return "system"
    return "unknown"


def _message_id(message: Any) -> str | None:
    mid = getattr(message, "id", None)
    if mid:
        return str(mid)
    return None


def _message_name(message: Any) -> str | None:
    name = getattr(message, "name", None)
    if name:
        return str(name)
    return None


def _message_tool_calls(message: Any) -> list[dict[str, Any]]:
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        try:
            return [cast(dict[str, Any], tc) for tc in list(tool_calls)]
        except Exception:
            return [{"raw": repr(tool_calls)}]
    additional = getattr(message, "additional_kwargs", None) or {}
    if isinstance(additional, dict) and additional.get("tool_calls"):
        tc = additional.get("tool_calls")
        if isinstance(tc, list):
            return [cast(dict[str, Any], item) for item in tc if isinstance(item, dict)]
        return [{"raw": repr(tc)}]
    return []


def _message_content_text(message: Any) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("text"):
                parts.append(str(item["text"]))
            elif item is not None:
                parts.append(str(item))
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def normalize_stream_v2_chunk(chunk: StreamV2Chunk) -> StreamEvent | None:
    etype = chunk.get("type")
    if etype not in ("updates", "messages", "custom"):
        return None
    ns = tuple(chunk.get("ns") or ())
    data = chunk.get("data")

    if etype == "messages":
        message, meta = None, {}
        if isinstance(data, tuple) and len(data) == 2:
            message, meta = data
        else:
            message, meta = data, {}

        payload: dict[str, Any] = {
            "role": _message_role(message),
            "message_id": _message_id(message),
            "name": _message_name(message),
            "content_text": _message_content_text(message),
            "tool_calls": _message_tool_calls(message),
            "meta": _safe_jsonable(meta),
        }
        return StreamEvent(type="messages", ns=ns, at=_rfc3339_now(), payload=payload, raw=_safe_jsonable(chunk))

    if etype == "updates":
        return StreamEvent(
            type="updates",
            ns=ns,
            at=_rfc3339_now(),
            payload={"updates": _safe_jsonable(data)},
            raw=_safe_jsonable(chunk),
        )

    return StreamEvent(
        type="custom",
        ns=ns,
        at=_rfc3339_now(),
        payload={"custom": _safe_jsonable(data)},
        raw=_safe_jsonable(chunk),
    )


def iter_agent_stream_v2_events(
    agent: Any,
    *,
    input: dict[str, Any],
    config: dict[str, Any],
    subgraphs: bool = True,
) -> Iterable[StreamEvent]:
    stream = agent.stream(
        input,
        config=config,
        stream_mode=["updates", "messages", "custom"],
        version="v2",
        subgraphs=subgraphs,
    )
    for raw in stream:
        if isinstance(raw, dict):
            ev = normalize_stream_v2_chunk(cast(StreamV2Chunk, raw))
            if ev is not None:
                yield ev


def iter_legacy_text_deltas(events: Iterable[StreamEvent]) -> Iterable[str]:
    last_by_key: dict[tuple[tuple[str, ...], str], str] = {}
    for ev in events:
        if ev.type != "messages":
            continue
        role = str(ev.payload.get("role") or "")
        if role not in {"ai", "assistant"}:
            continue
        text = str(ev.payload.get("content_text") or "")
        if not text:
            continue

        mid = str(ev.payload.get("message_id") or "no-id")
        key = (ev.ns, mid)
        prev = last_by_key.get(key, "")
        if prev and text.startswith(prev):
            delta = text[len(prev) :]
        else:
            delta = text
        if delta:
            yield delta
        last_by_key[key] = text

