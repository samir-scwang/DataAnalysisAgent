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
        messages: list[Any],
        stop: list[str] | None = None,  # noqa: ARG002
        run_manager: Any | None = None,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="pong"))])

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        # The smoke test only needs a model object that accepts tool binding.
        _ = (tools, tool_choice, kwargs)
        return self


def test_create_chat_agent_invoke_smoke(tmp_path: Path) -> None:
    pytest.importorskip("deepagents")
    ctx = _Ctx(
        workspace_root=tmp_path,
        thread_id="tid:test",
        runtime=_RuntimeCfg(provider="local"),
    )
    agent = create_chat_agent(
        ctx,
        model=_StubChatModel(),
        checkpointer=MemorySaver(),
        skills=[],
    )

    result = agent.invoke(
        {"messages": [{"role": "user", "content": "ping"}]},
        config={"configurable": {"thread_id": ctx.thread_id}},
    )

    assert result is not None
    messages = result.get("messages") if isinstance(result, dict) else None
    assert messages, f"expected messages in result, got: {result!r}"
    assert str(messages[-1].content).strip() == "pong"

