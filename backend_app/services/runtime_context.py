from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..models.session_meta import SessionMeta
from ..models.workspace import Workspace
from ..settings import settings as app_settings
from .chat import ChatRuntimeConfig, build_chat_runtime_config
from .workspace_access import resolve_workspace_root as resolve_db_workspace_root


THREAD_ID_NAMESPACE = "deepanalyze.chat_v2"


def build_thread_id(
    *,
    user_id: str,
    workspace_id: str,
    session_id: str,
    namespace: str = THREAD_ID_NAMESPACE,
) -> str:
    """
    Deterministic mapping for LangGraph/Deep Agents thread identity.

    Rule:
    - Thread identity MUST be uniquely determined by (user_id, workspace_id, session_id).
    - Include a namespace to avoid collisions across products/environments.
    - Use a fixed-length digest to avoid leaking raw identifiers while staying stable.
    """
    payload = {
        "v": 1,
        "ns": str(namespace or "").strip() or THREAD_ID_NAMESPACE,
        "user_id": str(user_id or "").strip(),
        "workspace_id": str(workspace_id or "").strip(),
        "session_id": str(session_id or "").strip(),
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"tid:{payload['ns']}:{digest}"


@dataclass(frozen=True)
class RuntimeContext:
    user_id: str
    workspace_id: str
    session_id: str
    workspace_root: Path
    runtime: ChatRuntimeConfig
    thread_id: str
    settings: Any

    @property
    def thread_tuple(self) -> tuple[str, str, str]:
        return (self.user_id, self.workspace_id, self.session_id)

    def to_langgraph_config(self) -> dict[str, Any]:
        # Minimal, conventional shape: LangGraph expects configurable thread_id.
        return {"configurable": {"thread_id": self.thread_id}}


def build_runtime_context(
    *,
    workspace: Workspace,
    session_meta: SessionMeta,
    runtime_payload: dict[str, Any] | None = None,
) -> RuntimeContext:
    runtime = build_chat_runtime_config(runtime_payload)
    workspace_root = resolve_db_workspace_root(workspace)
    thread_id = build_thread_id(
        user_id=workspace.user_id,
        workspace_id=workspace.workspace_id,
        session_id=session_meta.session_id,
    )
    return RuntimeContext(
        user_id=workspace.user_id,
        workspace_id=workspace.workspace_id,
        session_id=session_meta.session_id,
        workspace_root=workspace_root,
        runtime=runtime,
        thread_id=thread_id,
        settings=app_settings,
    )

