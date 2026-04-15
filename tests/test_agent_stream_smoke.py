from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.chat_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import MemorySaver

from backend_app.agent.factory import create_chat_agent
from backend_app.agent.streaming import iter_agent_stream_v2_events, iter_legacy_text_deltas, normalize_stream_v2_chunk


@dataclass(frozen=True)
class _RuntimeCfg:
    provider: str = "local"
    model: str = "fake"
    api_base: str = ""
    api_key: str = ""
    temperature: float = 0.0


@dataclass(frozen=True)
class _Ctx:
    workspace_root: Path
    thread_id: str
    runtime: _RuntimeCfg


class _StubChatModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:  # noqa: D401
        return "stub-chat"

    def _generate(
        self,
        messages: list[Any],  # noqa: ARG002
        stop: list[str] | None = None,  # noqa: ARG002
        run_manager: Any | None = None,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="pong"))])

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable | BaseTool],  # noqa: ARG002
        *,
        tool_choice: str | None = None,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self


def test_agent_stream_v2_smoke(tmp_path: Path) -> None:
    pytest.importorskip("deepagents")
    ctx = _Ctx(workspace_root=tmp_path, thread_id="tid:test-stream", runtime=_RuntimeCfg(provider="local"))
    agent = create_chat_agent(ctx, model=_StubChatModel(), checkpointer=MemorySaver(), skills=[])

    events = list(
        iter_agent_stream_v2_events(
            agent,
            input={"messages": [{"role": "user", "content": "ping"}]},
            config={"configurable": {"thread_id": ctx.thread_id}},
            subgraphs=True,
        )
    )
    assert events, "expected at least one v2 stream event"
    assert any(ev.type == "updates" for ev in events), "expected updates events to be preserved"
    assert any(ev.type == "messages" for ev in events), "expected messages events to be preserved"

    deltas = "".join(iter_legacy_text_deltas(events))
    assert "pong" in deltas


def test_normalize_preserves_tool_calls() -> None:
    msg = AIMessage(
        content="",
        tool_calls=[
            {
                "name": "demo_tool",
                "args": {"x": 1},
                "id": "call_1",
                "type": "tool_call",
            }
        ],
    )
    chunk = {"type": "messages", "ns": ("root",), "data": (msg, {"langgraph_node": "model"})}
    ev = normalize_stream_v2_chunk(chunk)  # type: ignore[arg-type]
    assert ev is not None
    assert ev.type == "messages"
    assert ev.payload["tool_calls"] and ev.payload["tool_calls"][0]["name"] == "demo_tool"

