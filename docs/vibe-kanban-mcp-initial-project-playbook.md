# Vibe Kanban MCP → Initial Project 建单手册

本手册把 `docs/vibe-kanban-deepagents-migration.md` 中的 Epic 与任务，映射为 **Vibe Kanban MCP** 的调用顺序，目标项目为云端的 **Initial Project**（或你组织下同名的 Project）。

**前置条件**

1. 本机已安装并登录 [Vibe Kanban](https://vibekanban.com/)（Cloud 或自建），且存在组织与 **Initial Project**。  
2. 在 **Cursor / Claude / 其他 MCP 客户端** 中已配置 `vibe_kanban` MCP（与仓库 `.cursor/mcp.json` 一致即可）：

```json
{
  "mcpServers": {
    "vibe_kanban": {
      "command": "npx",
      "args": ["-y", "vibe-kanban@latest", "--mcp"]
    }
  }
}
```

3. 在 **已关联 Initial Project 的 Workspace会话** 里执行 MCP 最佳：`project_id` 可从上下文推断；否则必须手动传入 `project_id`。

官方 MCP 说明：<https://vibekanban.com/docs/integrations/vibe-kanban-mcp-server>

---

## 一步：解析 `organization_id` 与 `project_id`

在 MCP 已连接的会话里让代理依次执行（或你自己在支持 MCP 的客户端里点工具）：

1. **`list_organizations`** — 记录你的组织 UUID。  
2. **`list_projects`**，参数：`organization_id: <上一步的 UUID>` — 在返回列表中找到 **Initial Project**，记下 **`project_id`**。

若客户端支持 **`get_context`** 且当前工作区已绑定 Initial Project，可直接从返回里取 `project_id`。

---

## 二步（可选）：建 Epic 父工单

用 **`create_issue`** 建一条父级 Issue，便于在板子上折叠子任务：

| 字段 | 值 |
|------|-----|
| `project_id` | Initial Project 的 UUID |
| `title` | `Epic: DeepAgents Migration (CompositeBackend)` |
| `priority` | `high` |
| `description` | 见下方「Epic 描述」 |

**Epic 描述**（粘贴到 `description`）：

```markdown
目标：在 DeepAnalyze chat_v2 中用 LangChain + LangGraph + Deep Agents 替换主对话路径；后端采用 CompositeBackend（StateBackend default + `/workspace/` LocalShellBackend + `/memories/` StoreBackend）。生产默认关闭 LocalShell，见设计文档。

设计文档（仓库内）：`docs/vibe-kanban-deepagents-migration.md`

标签建议：backend, agent, langgraph, security, migration
```

记下返回的 **`issue_id`** 作为 **`parent_issue_id`**，下面每条子任务创建时传入同一 `parent_issue_id` 即可在板子上嵌套在 Epic 下。

---

## 脚本（推荐）

工单标题与正文以 **`docs/vibe-kanban-deepagents-migration.md` §9** 为准，单一数据源在：

- `scripts/vibe-kanban-canonical-issues.mjs`（`CANONICAL_CHILDREN` + Epic）

命令（需本机 Vibe Kanban 已登录、`NO_PROXY` 含 localhost）：

```bash
# 新建：1 Epic + 14 子任务（Initial Project）
node scripts/push-vibe-kanban-issues.mjs

# 已建过卡：按 §9 批量更新标题/描述/优先级（含 T-DA 编号）
node scripts/sync-vibe-kanban-canonical.mjs
```

说明：**没有新建多个「看板 Project」**，只是在 **Initial Project** 下创建/更新 **Issue 卡片**。

---

## 三步：批量创建子任务（MCP `create_issue`）

对下表中每一行调用一次 **`create_issue`**（与 §9 一致；若已用脚本可跳过本节）：

- `project_id`：Initial Project  
- `parent_issue_id`：若已建 Epic，填 Epic 的 `issue_id`；否则省略  
- `title`：英文短标题（下表第一列）  
- `description`：中文说明（下表第二列）  
- `priority`：见第三列  

| title | description（工单正文） | priority |
|-------|-------------------------|----------|
| Add agent dependencies | 在 `pyproject.toml` 增加 deepagents、langchain、langgraph；可选 store 相关依赖；`uv lock` / 测试通过。线索：`pyproject.toml` | medium |
| CompositeBackend factory | 实现 `StateBackend` default + `/workspace/` + `/memories/` 路由；长前缀优先；单测 `agent/backends.py`。 | high |
| Store namespace isolation | `StoreBackend` 的 namespace 必须包含 user 与 workspace，禁止多租户串数据；写单测。 | urgent |
| LocalShell feature flag | `DEEPANALYZE_AGENT_LOCAL_SHELL` 生产默认 0；文档说明 LocalShell 风险；未开启时不挂载 LocalShell。 | urgent |
| Feature flag agent path | `DEEPANALYZE_AGENT_ENABLED` 关闭时仍走旧 `bot_stream`。线索：`settings.py`, `routers/chat.py`。 | high |
| create_deep_agent wiring | `create_deep_agent` 传入 `backend`, `store`, `checkpointer`；最小 `invoke` 冒烟。线索：`agent/factory.py`。 | high |
| thread_id mapping | `thread_id` 与 `user_id` / `workspace_id` / `session_id` 对齐；单测。线索：`agent/graph_config.py`。 | medium |
| Stream v2 adapter | `agent.stream(..., version="v2", subgraphs=True)`；`updates`+`messages`；映射 NDJSON/SSE。线索：`agent/streaming.py`。 | medium |
| HITL for execute | `interrupt_on` 覆盖危险工具；checkpointer + resume API。线索：`routers/agent.py`。 | high |
| Filesystem permissions | `permissions` 与产品一致（如 `/memories/` 只读或 deny 规则）。线索：`agent/graph_config.py`。 | medium |
| Frontend agent stream | 前端解析流式事件；工具/子代理时间线，可与 command-history 融合。线索：`frontend/`。 | medium |
| Session sync ADR | 选定 Graph checkpointer 与 MySQL/Redis 会话双写或投影；写成 ADR。线索：`docs/`。 | low |
| Production sandbox backend | 生产关闭 LocalShell 时：Modal/Daytona 等 Sandbox 或仅自定义 execute Tool。线索：`agent/backends.py`。 | high |
| Deprecate legacy stream | 文档化默认切换日程与 flag；最终移除旧 `bot_stream` 路径。线索：`services/chat.py`。 | low |

（可选）创建工单后，用 **`list_tags`** / **`add_issue_tag`** 为项目中的标签（如 `backend`, `agent`, `p0`）绑定到对应 Issue。

---

## 四步：一段式 MCP 提示词（粘贴到已连接 Vibe Kanban MCP 的会话）

把下面整段复制到 **已启用 vibe_kanban MCP** 的 Cursor / Claude 对话中（若已知 `project_id`，在首行补上）：

```text
使用 vibe_kanban MCP，在 Initial Project 中完成以下操作：

1. 若我不知道 project_id：先 list_organizations，再 list_projects 找到名为「Initial Project」的 project_id。
2. 创建父工单：title = "Epic: DeepAgents Migration (CompositeBackend)"，priority = high，description 说明目标见仓库 docs/vibe-kanban-deepagents-migration.md（CompositeBackend + LocalShell + StoreBackend + 生产关 LocalShell）。
3. 在该 Epic 下创建子工单（create_issue 带 parent_issue_id），标题与描述严格使用我下面列表（title 英文，description 中文，priority 按列）：

Add agent dependencies |在 pyproject 增加 deepagents/langchain/langgraph；uv 与测试通过。| medium
CompositeBackend factory | StateBackend default + /workspace/ + /memories/ 路由与单测。| high
Store namespace isolation | StoreBackend 多租户 namespace单测。| urgent
LocalShell feature flag | 生产默认关闭 LocalShell。| urgent
Feature flag agent path | 关闭时走旧 bot_stream。| high
create_deep_agent wiring | store+checkpointer+backend invoke。| high
thread_id mapping | 与 session 对齐。| medium
Stream v2 adapter | v2 流式与前端映射。| medium
HITL for execute | interrupt_on + resume。| high
Filesystem permissions | permissions 规则。| medium
Frontend agent stream | 前端工具时间线。| medium
Session sync ADR | 双写或投影 ADR。| low
Production sandbox backend |生产 Sandbox 路径。| high
Deprecate legacy stream | 废弃旧流式计划。| low

4. 完成后列出新建 issue 的 id 与 title 摘要。
```

---

## 若 MCP 仍不可用

1. 确认 Vibe Kanban 桌面/Web 客户端已登录且后台服务在跑。  
2. 在 Cursor **Settings → MCP** 确认 `vibe_kanban` 无报错。  
3. 在 **Vibe Kanban 内** 打开绑定 Initial Project 的 Workspace，再在该 Workspace 的 Agent 里使用 MCP（便于 `get_context` 推断 `project_id`）。  

无法自动连接时，可用本文 **第三节表格** 在网页上手动建 Issue，内容与 MCP 等价。

---

*与 `docs/vibe-kanban-deepagents-migration.md` §9–§11 对齐；Epic/子任务数量以该文档为准。*
