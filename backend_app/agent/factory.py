from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend_app.settings import Settings, settings as global_settings

from .backends import build_composite_backend
from .checkpoints import CheckpointerHandle, build_checkpointer
from .graph_config import GraphConfig, build_filesystem_permissions, build_interrupt_on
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


def _default_skills_dirs() -> list[str]:
    # Repository-local skills (Codex/OMX skills) are a good default for dev.
    root = Path(__file__).resolve().parents[2]
    candidate = root / ".codex" / "skills"
    if candidate.exists():
        return [str(candidate)]
    return []


def build_chat_model(*, provider: str, model: str, api_base: str, api_key: str, temperature: float) -> Any:
    """
    Minimal multi-provider model factory.

    The legacy chat service supports {local, heywhale, custom}; we keep the same
    provider vocabulary for migration safety.
    """
    from langchain_openai import ChatOpenAI

    normalized_provider = (provider or "").strip().lower() or "local"
    if normalized_provider not in {"local", "heywhale", "custom"}:
        normalized_provider = "local"

    # ChatOpenAI uses OPENAI-compatible Chat Completions APIs.
    # - local: uses settings.api_base with dummy key upstream expects.
    # - heywhale/custom: caller supplies base/key (validated upstream).
    return ChatOpenAI(
        model=str(model or "").strip() or "gpt-4o-mini",
        base_url=str(api_base or "").strip() or None,
        api_key=str(api_key or "").strip() or None,
        temperature=float(temperature) if temperature is not None else 0.4,
    )


def create_chat_agent(
    ctx: Any,
    *,
    active_settings: Settings = global_settings,
    model: Any | None = None,
    system_prompt: str | None = None,
    skills: list[str] | None = None,
    tools: list[Any] | None = None,
    backend: Any | None = None,
    store: Any | None = None,
    checkpointer: Any | None = None,
) -> Any:
    """
    Deep Agents factory for the chat runtime.

    Compat goals:
    - Accepts the new services RuntimeContext (preferred) or any object that
      exposes `.runtime.{provider,model,api_base,api_key,temperature}` plus
      `.thread_id` and `.workspace_root`.
    - Keeps old multi-provider vocabulary unchanged.
    """
    from deepagents.backends import FilesystemBackend
    from deepagents import create_deep_agent
    from langchain_core.tools import tool
    from langgraph.store.memory import InMemoryStore
    runtime = getattr(ctx, "runtime", None)
    if runtime is None:
        raise TypeError("create_chat_agent(ctx) requires ctx.runtime")

    workspace_root = getattr(ctx, "workspace_root", None)
    if workspace_root is None:
        # Fall back to configured workspace base dir for non-service contexts.
        workspace_root = Path(active_settings.workspace_base_dir).resolve()

    if backend is None:
        if all(hasattr(ctx, field) for field in ("user_id", "workspace_id", "thread_id", "workspace_root", "settings")):
            backend = build_composite_backend(ctx)
        else:
            # Keep the virtual path contract stable even for lightweight contexts:
            # - /workspace/ always maps to the request workspace root
            # - /memories/ exists (ephemeral) so permission boundaries are consistent
            from deepagents.backends import CompositeBackend, StateBackend

            backend = CompositeBackend(
                default=StateBackend(),
                routes={
                    "/workspace/": FilesystemBackend(root_dir=str(workspace_root), virtual_mode=True),
                    "/memories/": StateBackend(),
                },
                artifacts_root="/",
            )

    if store is None:
        store = InMemoryStore()

    if checkpointer is None:
        handle = build_checkpointer(active_settings)
        checkpointer = handle.checkpointer

    if model is None:
        model = build_chat_model(
            provider=getattr(runtime, "provider", "local"),
            model=getattr(runtime, "model", ""),
            api_base=getattr(runtime, "api_base", ""),
            api_key=getattr(runtime, "api_key", ""),
            temperature=getattr(runtime, "temperature", 0.4),
        )

    if system_prompt is None:
        system_prompt = (
            "You are DeepAnalyze Chat_v2, a helpful assistant. "
            "Be concise, correct, and use tools when appropriate."
        )

    if skills is None:
        skills = _default_skills_dirs()

    @tool
    def get_runtime_identity() -> str:
        """Return a short runtime identity string for debugging."""
        thread_id = getattr(ctx, "thread_id", "") or ""
        provider = str(getattr(runtime, "provider", "") or "")
        return f"thread_id={thread_id} provider={provider}"

    @tool
    def delete_file(file_path: str) -> str:
        """
        Delete a file under /workspace/.

        This is intentionally narrow: it refuses deletes outside the request
        workspace root and refuses deleting likely-sensitive targets.
        """
        # Keep the tool contract aligned with Deep Agents: absolute virtual paths.
        normalized = str(file_path or "").replace("\\", "/")
        if not normalized.startswith("/workspace/"):
            return "Error: delete_file only supports paths under /workspace/."
        rel = normalized.removeprefix("/workspace/").lstrip("/")
        if not rel:
            return "Error: refusing to delete workspace root."

        lower = rel.lower()
        if lower.startswith(".git/") or lower == ".git":
            return "Error: refusing to delete .git contents."
        if lower.startswith(".env") or "/.env" in lower or lower.endswith((".pem", ".key")) or "id_rsa" in lower:
            return "Error: refusing to delete sensitive files."

        root = Path(workspace_root).resolve()
        target = (root / rel).resolve()
        if root not in target.parents and target != root:
            return "Error: resolved path escapes workspace root."
        if not target.exists():
            return f"Error: file does not exist: {normalized}"
        if target.is_dir():
            return "Error: refusing to delete directories."
        target.unlink()
        return f"Deleted {normalized}"

    extra_tools: list[Any] = [get_runtime_identity, delete_file]
    if tools:
        extra_tools.extend(list(tools))

    return create_deep_agent(
        name="deepanalyze-chat-v2",
        model=model,
        tools=extra_tools,
        system_prompt=system_prompt,
        backend=backend,
        skills=skills,
        store=store,
        checkpointer=checkpointer,
        interrupt_on=build_interrupt_on(),
        permissions=build_filesystem_permissions(),
    )

