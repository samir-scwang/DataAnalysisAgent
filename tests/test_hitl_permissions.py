from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

import pytest
from langchain_core.language_models.chat_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from backend_app.agent.factory import create_chat_agent


@dataclass(frozen=True)
class _RuntimeCfg:
    provider: str = "local"
    model: str = "fake"
    api_base: str = ""
    api_key: str = ""
    temperature: float = 0.0


@dataclass
class _Ctx:
    workspace_root: Path
    thread_id: str
    runtime: _RuntimeCfg


class _ToolCallingStub(BaseChatModel):
    def __init__(self, tool_name: str, tool_args: dict[str, Any]):
        super().__init__()
        self._tool_name = tool_name
        self._tool_args = tool_args
        self._step = 0

    @property
    def _llm_type(self) -> str:  # noqa: D401
        return "stub-chat"

    def _generate(  # noqa: PLR0913
        self,
        messages: list[Any],  # noqa: ARG002
        stop: list[str] | None = None,  # noqa: ARG002
        run_manager: Any | None = None,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> ChatResult:
        if self._step == 0:
            self._step += 1
            msg = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": self._tool_name,
                        "args": dict(self._tool_args),
                        "id": "t1",
                        "type": "tool_call",
                    }
                ],
            )
            return ChatResult(generations=[ChatGeneration(message=msg)])
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable | BaseTool],  # noqa: ARG002
        *,
        tool_choice: str | None = None,  # noqa: ARG002
        **kwargs: Any,  # noqa: ARG002
    ) -> Runnable[LanguageModelInput, AIMessage]:
        return self


def _invoke_interrupt(agent: Any, ctx: _Ctx, user_text: str) -> dict[str, Any]:
    res = agent.invoke(
        {"messages": [{"role": "user", "content": user_text}]},
        config={"configurable": {"thread_id": ctx.thread_id}},
    )
    assert isinstance(res, dict)
    assert "__interrupt__" in res, f"expected HITL interrupt, got keys={list(res.keys())}"
    return res


def test_hitl_write_file_approve_and_reject(tmp_path: Path) -> None:
    pytest.importorskip("deepagents")
    ctx = _Ctx(workspace_root=tmp_path, thread_id="tid:hitl:write", runtime=_RuntimeCfg())

    model = _ToolCallingStub(
        "write_file",
        {"file_path": "/workspace/x.txt", "content": "hello"},
    )
    agent = create_chat_agent(ctx, model=model, checkpointer=MemorySaver(), skills=[])

    _invoke_interrupt(agent, ctx, "write a file")

    # Reject branch: tool does not run.
    reject = agent.invoke(
        Command(resume={"decisions": [{"type": "reject", "message": "nope"}]}),
        config={"configurable": {"thread_id": ctx.thread_id}},
    )
    assert isinstance(reject, dict)
    assert not (tmp_path / "x.txt").exists()

    # Approve branch: tool runs and writes the file.
    model2 = _ToolCallingStub(
        "write_file",
        {"file_path": "/workspace/y.txt", "content": "ok"},
    )
    agent2 = create_chat_agent(ctx, model=model2, checkpointer=MemorySaver(), skills=[])
    _invoke_interrupt(agent2, ctx, "write a file")
    approve = agent2.invoke(
        Command(resume={"decisions": [{"type": "approve"}]}),
        config={"configurable": {"thread_id": ctx.thread_id}},
    )
    assert isinstance(approve, dict)
    assert (tmp_path / "y.txt").read_text(encoding="utf-8") == "ok"


def test_permissions_deny_memories_write(tmp_path: Path) -> None:
    pytest.importorskip("deepagents")
    ctx = _Ctx(workspace_root=tmp_path, thread_id="tid:hitl:mem", runtime=_RuntimeCfg())

    model = _ToolCallingStub(
        "write_file",
        {"file_path": "/memories/notes.md", "content": "hi"},
    )
    agent = create_chat_agent(ctx, model=model, checkpointer=MemorySaver(), skills=[])

    _invoke_interrupt(agent, ctx, "write memory")

    res = agent.invoke(
        Command(resume={"decisions": [{"type": "approve"}]}),
        config={"configurable": {"thread_id": ctx.thread_id}},
    )
    assert isinstance(res, dict)
    assert not (tmp_path / "memories" / "notes.md").exists()

    # Confirm an explicit permission error is surfaced via tool result.
    messages = res.get("messages") or []
    tool_errors = [m for m in messages if getattr(m, "type", "") == "tool" and "permission denied" in str(getattr(m, "content", "")).lower()]
    assert tool_errors, f"expected permission denied tool message, got: {messages!r}"


def test_hitl_delete_file_approve(tmp_path: Path) -> None:
    pytest.importorskip("deepagents")
    victim = tmp_path / "todel.txt"
    victim.write_text("bye", encoding="utf-8")

    ctx = _Ctx(workspace_root=tmp_path, thread_id="tid:hitl:del", runtime=_RuntimeCfg())
    model = _ToolCallingStub("delete_file", {"file_path": "/workspace/todel.txt"})
    agent = create_chat_agent(ctx, model=model, checkpointer=MemorySaver(), skills=[])

    _invoke_interrupt(agent, ctx, "delete it")
    agent.invoke(
        Command(resume={"decisions": [{"type": "approve"}]}),
        config={"configurable": {"thread_id": ctx.thread_id}},
    )

    assert not victim.exists()

