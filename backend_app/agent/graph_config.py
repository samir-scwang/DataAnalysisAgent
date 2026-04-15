from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GraphConfig:
    graph_id: str = "default"
    streaming_mode: str = "events"
    default_timeout_sec: int = 120


def build_interrupt_on() -> dict[str, bool | dict]:
    """
    Deep Agents native HITL gates.

    IMPORTANT: tools not listed here will auto-approve by default.
    """
    # `InterruptOnConfig` is a TypedDict in langchain. We return plain dicts to
    # avoid importing optional HITL modules at import time.
    approve_reject_edit = {"allowed_decisions": ["approve", "edit", "reject"]}
    approve_reject = {"allowed_decisions": ["approve", "reject"]}

    return {
        # Execution is always high-risk (even in sandbox) and must not be silent.
        "execute": approve_reject_edit,
        # File mutations are gated to avoid silent destructive edits.
        "write_file": approve_reject_edit,
        "edit_file": approve_reject_edit,
        # Our custom destructive operation.
        "delete_file": approve_reject,
    }


def build_filesystem_permissions():
    """
    Filesystem permission rules for Deep Agents.

    Rule evaluation is first-match-wins. If no rule matches, the call is allowed,
    so we end with explicit deny-all rules to enforce boundaries.
    """
    from deepagents.middleware.permissions import FilesystemPermission

    # Sensitive targets should never be written by the agent.
    sensitive_write_paths = [
        "/workspace/**/.env",
        "/workspace/**/.env.*",
        "/workspace/**/*.pem",
        "/workspace/**/*.key",
        "/workspace/**/*id_rsa*",
        "/workspace/**/*credentials*",
        "/workspace/**/*secret*",
        "/workspace/**/.git/**",
    ]

    return [
        # --- Reads ---
        FilesystemPermission(operations=["read"], paths=["/workspace/**"], mode="allow"),
        FilesystemPermission(operations=["read"], paths=["/memories/**"], mode="allow"),
        FilesystemPermission(operations=["read"], paths=["/**"], mode="deny"),
        # --- Writes ---
        FilesystemPermission(operations=["write"], paths=sensitive_write_paths, mode="deny"),
        FilesystemPermission(operations=["write"], paths=["/workspace/**"], mode="allow"),
        FilesystemPermission(operations=["write"], paths=["/memories/**"], mode="deny"),
        FilesystemPermission(operations=["write"], paths=["/**"], mode="deny"),
    ]


# ---------------------------------------------------------------------------
# Resume payload schema (for API boundary / typed validation)
# ---------------------------------------------------------------------------

from typing import Any, Literal, NotRequired, TypedDict


class ResumeApproveDecision(TypedDict):
    type: Literal["approve"]


class ResumeRejectDecision(TypedDict):
    type: Literal["reject"]
    message: NotRequired[str]


class ResumeEditAction(TypedDict):
    name: str
    args: dict[str, Any]


class ResumeEditDecision(TypedDict):
    type: Literal["edit"]
    edited_action: ResumeEditAction


ResumeDecision = ResumeApproveDecision | ResumeRejectDecision | ResumeEditDecision


class HITLResumePayload(TypedDict):
    """
    Payload for `Command(resume=...)` to continue a HITL-interrupted graph run.

    Shape matches `langchain.agents.middleware.human_in_the_loop.HITLResponse`.
    """

    decisions: list[ResumeDecision]

