/**
 * Canonical issue list — must match docs/vibe-kanban-deepagents-migration.md §9 (T-DA-P0 / P1 / P2).
 * Used by push-vibe-kanban-issues.mjs and sync-vibe-kanban-canonical.mjs
 */
export const EPIC = {
  title: "Epic: DeepAgents Migration (CompositeBackend)",
  priority: "high",
  description: `目标：在 DeepAnalyze chat_v2 中用 LangChain + LangGraph + Deep Agents 替换主对话路径；后端采用 CompositeBackend（StateBackend default + \`/workspace/\` LocalShellBackend + \`/memories/\` StoreBackend）。生产默认关闭 LocalShell。

设计文档：\`docs/vibe-kanban-deepagents-migration.md\` §9–§11
Playbook：\`docs/vibe-kanban-mcp-initial-project-playbook.md\`

标签建议：backend, agent, langgraph, security, migration`,
};

/** @type {{ docId: string, title: string, aliases?: string[], description: string, priority: string }[]} */
export const CANONICAL_CHILDREN = [
  {
    docId: "T-DA-P0-01",
    title: "Add agent dependencies",
    aliases: [],
    description:
      "**T-DA-P0-01** — 验收：`uv` 可安装；`import deepagents` / `langgraph` 无冲突；CI 通过。\n线索：`pyproject.toml`",
    priority: "medium",
  },
  {
    docId: "T-DA-P0-02",
    title: "CompositeBackend factory",
    aliases: [],
    description:
      "**T-DA-P0-02** — 验收：`/workspace/`、`/memories/`、`default` 路由单测；长前缀优先。\n线索：`agent/backends.py`",
    priority: "high",
  },
  {
    docId: "T-DA-P0-03",
    title: "Store namespace isolation",
    aliases: [],
    description:
      "**T-DA-P0-03** — 验收：不同 user/workspace 写入同 key 不互见。\n线索：`agent/backends.py`, `tests/`",
    priority: "urgent",
  },
  {
    docId: "T-DA-P0-04",
    title: "LocalShell gated by flag",
    aliases: ["LocalShell feature flag"],
    description:
      "**T-DA-P0-04** — 验收：生产 `DEEPANALYZE_AGENT_LOCAL_SHELL=0` 时不挂载 LocalShell。\n线索：`settings.py`, `agent/factory.py`",
    priority: "urgent",
  },
  {
    docId: "T-DA-P0-05",
    title: "Feature flag agent path",
    aliases: [],
    description:
      "**T-DA-P0-05** — 验收：`DEEPANALYZE_AGENT_ENABLED` 关闭时行为与今完全一致（旧链路）。\n线索：`settings.py`, `routers/chat.py`",
    priority: "high",
  },
  {
    docId: "T-DA-P1-01",
    title: "create_deep_agent wiring",
    aliases: [],
    description:
      "**T-DA-P1-01** — 验收：store + checkpointer + backend 一次 `invoke` 成功。\n线索：`agent/factory.py`",
    priority: "high",
  },
  {
    docId: "T-DA-P1-02",
    title: "thread_id mapping",
    aliases: [],
    description:
      "**T-DA-P1-02** — 验收：`user` / `workspace` / `session` 与 thread 一一对应；单测。\n线索：`agent/graph_config.py`",
    priority: "medium",
  },
  {
    docId: "T-DA-P1-03",
    title: "Stream v2 adapter",
    aliases: [],
    description:
      "**T-DA-P1-03** — 验收：`updates` + `messages`；`ns` 区分子代理；NDJSON/SSE。\n线索：`agent/streaming.py`",
    priority: "high",
  },
  {
    docId: "T-DA-P1-04",
    title: "HITL execute",
    aliases: ["HITL for execute"],
    description:
      "**T-DA-P1-04** — 验收：interrupt + resume 文档与单测。\n线索：`routers/agent.py`",
    priority: "high",
  },
  {
    docId: "T-DA-P1-05",
    title: "Permissions rules",
    aliases: ["Filesystem permissions"],
    description:
      "**T-DA-P1-05** — 验收：deny 危险前缀或仅读 `/memories/` 等与产品一致。\n线索：`agent/graph_config.py`",
    priority: "medium",
  },
  {
    docId: "T-DA-P2-01",
    title: "Frontend stream + tool UI",
    aliases: ["Frontend agent stream"],
    description:
      "**T-DA-P2-01** — 验收：与 command-history 融合或新组件。\n线索：`frontend/`",
    priority: "medium",
  },
  {
    docId: "T-DA-P2-02",
    title: "Session sync ADR",
    aliases: [],
    description:
      "**T-DA-P2-02** — 验收：选定双写或投影，写 ADR。\n线索：`docs/`",
    priority: "low",
  },
  {
    docId: "T-DA-P2-03",
    title: "Production Sandbox path",
    aliases: ["Production sandbox backend"],
    description:
      "**T-DA-P2-03** — 验收：LocalShell 关时 Modal/Daytona 或 Tool execute。\n线索：`agent/backends.py`",
    priority: "high",
  },
  {
    docId: "T-DA-P2-04",
    title: "Deprecate legacy stream",
    aliases: [],
    description:
      "**T-DA-P2-04** — 验收：flag 默认 on；文档迁移日程。\n线索：`services/chat.py`",
    priority: "low",
  },
];
