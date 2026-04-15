from __future__ import annotations

from dataclasses import dataclass

from backend_app.settings import Settings, settings as global_settings

from .backends import CheckpointerHandle, build_checkpointer
from .graph_config import GraphConfig
from .runtime_context import RuntimeContext
from .streaming import StreamingConfig


@dataclass(frozen=True)
class AgentRuntime:
    context: RuntimeContext
    graph: GraphConfig
    streaming: StreamingConfig
    checkpointer: CheckpointerHandle


def create_agent(
    *,
    request_id: str = "import-only",
    active_settings: Settings = global_settings,
) -> AgentRuntime:
    """
    Factory entrypoint for the agent runtime.

    This is intentionally a thin scaffold so migrations can land safely.
    """
    context = RuntimeContext.for_request(request_id=request_id, deployment=active_settings.deployment)
    graph = GraphConfig(
        graph_id=active_settings.agent_graph_id,
        streaming_mode=active_settings.agent_streaming_mode,
        default_timeout_sec=active_settings.agent_default_timeout_sec,
    )
    streaming = StreamingConfig(mode=active_settings.agent_streaming_mode if active_settings.agent_streaming_mode else "events")
    checkpointer = build_checkpointer(active_settings)
    return AgentRuntime(context=context, graph=graph, streaming=streaming, checkpointer=checkpointer)

