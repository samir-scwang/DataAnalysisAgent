# Vibe Kanban — Deep Agents / LangGraph 迁移（完整设计与工作目录）

本文档给出一套**可验收**的架构设计，核心为 **Deep Agents + `CompositeBackend`**：在统一虚拟路径空间下组合 **`LocalShellBackend`（工作区文件 + 本机 shell）** 与 **`StoreBackend`（跨会话长期记忆）**，并可选 **`StateBackend`（线程内草稿）**。另含 Vibe Kanban 任务清单与仓库目录树。

**官方参考**（实现时以最新文档为准）：

- [Backends](https://docs.langchain.com/oss/python/deepagents/backends)（Composite / LocalShell / Store / State）
- [Customization](https://docs.langchain.com/oss/python/deepagents/customization)
- [Streaming](https://docs.langchain.com/oss/python/deepagents/streaming)
- [Human-in-the-loop](https://docs.langchain.com/oss/python/deepagents/human-in-the-loop)
- [Sandboxes](https://docs.langchain.com/oss/python/deepagents/sandboxes)（生产替代 LocalShell）

**标签建议**：`backend` `agent` `langgraph` `reliability` `frontend` `migration` `security`  
**Epic 名称（看板）**：`DeepAgents Migration` 或 `LC-LG-Agent Harness`

---

## 1. 目标与非目标

### 1.1 目标

- 用 **LangChain + LangGraph + Deep Agents（`create_deep_agent`）** 替代当前「手写流式 + 标签解析」的主对话路径；**内置文件工具 + `execute`（shell）** 由 **CompositeBackend** 提供，减少自研工具面。
- **路径语义**：代理在**虚拟绝对路径**下操作（如 `/workspace/...`、`/memories/...`），由 Composite **路由到不同后端**；`ls` / `glob` / `grep` 聚合结果保留路径前缀。
- **长期记忆**：用户/工作区维度的笔记、偏好、跨 session 摘要落在 **`/memories/` → `StoreBackend`**，依赖 LangGraph **`store`**（Redis/Postgres/InMemory 等）。
- **工作区与终端**：会话当前工作目录映射到 **`/workspace/` → `LocalShellBackend`**（真实目录 = 解析后的 `workspace_root`），获得 **读写文件 + `execute` 跑 shell/python/pip**（与 Deep Agents 文档一致）。
- **thread_id** 与现有 Session 对齐；**checkpointer** 持久图状态；**HITL** 可拦截危险 shell/删文件等。
- 与现有 **JWT、Workspace、command_events、共享 venv** 共存；旧 `execute_code_safe` 可在过渡期作为 **fallback 或包装进同一 `root_dir`**。

### 1.2 非目标（首期可延后）

- 不在首期强制下线 `bot_stream`（feature flag 并行）。
- 不把 MySQL 消息表立刻废弃（见第 7 节）。
- 不在首期强制接入 Modal/Daytona；但 **生产默认应关闭 LocalShell**，见第 4 节。

---

## 2. 架构总览

```text
+------------------------------------------------------------------+
|                     FastAPI (现有)                               |
|  JWT, workspaces, sessions, files, execute, pip-install, chat    |
+------------------------------+-----------------------------------+
|  backend_app/agent/                                            |
|  factory.py  -> create_deep_agent(                             |
|                    backend=CompositeBackend(...),              |
|                    store=..., checkpointer=...,                  |
|                    interrupt_on=..., permissions=... )           |
|  streaming.py -> agent.stream(..., stream_mode=...,           |
|                    subgraphs=True, version="v2") |
+------------------------------+-----------------------------------+
              |
              v
    CompositeBackend (虚拟路径路由)
    +----------------------------------------------------------------+
    | default: StateBackend()  ->  / 下临时草稿（单 thread，checkpoint） |
    | /workspace/ -> LocalShellBackend(root_dir=<workspace_root>)   |
    |              文件工具 + execute（本机 shell，见安全章节）      |
    | /memories/  -> StoreBackend(namespace=per user/workspace/…)  |
    |               跨 thread 持久「记忆文件」                      |
    +----------------------------------------------------------------+
              |
              v
    Chat 模型 (ChatOpenAI 等)     LangGraph Store / Checkpointer
```

**原则**：

- **业务强约束**（谁能访问哪个 workspace）仍在 FastAPI + `workspace_paths` / `workspace_access`；**仅在通过鉴权后的请求里**构造当次 `CompositeBackend`（`root_dir` 已是该用户该 workspace 根目录）。
- **`StoreBackend.namespace` 必须隔离租户**；禁止依赖「assistant 默认共享命名空间」。
- LocalShell 的 **`execute` 可越界访问本机其他路径**（文档明确）；不能指望 `virtual_mode` 约束 shell —— **生产必须默认关 LocalShell 或换 Sandbox**。

---

## 3. CompositeBackend 完整设计

### 3.1 路径路由约定（建议）

| 虚拟前缀 | 后端 | 用途 |
|----------|------|------|
| **`/`（default）** | `StateBackend()` | 代理临时笔记、中间文件；仅当前 **thread** 内有效，随 checkpoint 走。 |
| **`/workspace/`** | `LocalShellBackend` | 绑定 **当前会话 workspace 根目录**（与现网 `resolve_owned_workspace_root` 一致）；`read_file` / `write_file` / `execute` 的 **cwd** 为该目录。 |
| **`/memories/`** | `StoreBackend` | 长期记忆：用户偏好、项目说明、跨 session 摘要；**跨 thread 持久**。 |

**更长前缀优先**（官方规则）：例如可再拆 `/memories/project/` 与 `/memories/user/` 多条路由。

### 3.2 构造示意（逻辑结构，非最终拷贝代码）

```python
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend, LocalShellBackend
from langgraph.store.memory import InMemoryStore  # 开发；生产换 Redis/Postgres等 BaseStore

# store 传给 create_deep_agent；StoreBackend 从运行时取同一 store
store = ...  # RedisStore / PostgresStore / InMemoryStore

backend = CompositeBackend(
    default=StateBackend(),
    routes={
        "/workspace/": LocalShellBackend(
            root_dir="/abs/path/to/current/workspace_root",
            env={"PATH": "...", **optional_passthrough},
            timeout=120,
            max_output_bytes=100_000,
            inherit_env=False,  # 建议显式最小环境，避免把宿主机密钥泄进 agent
        ),
        "/memories/": StoreBackend(
            namespace=lambda rt: (
                # 生产：用 Runtime / context schema注入的 user_id、workspace_id
                # 文档示例多用 rt.server_info.user.identity（LangGraph Server）
                # 自建 FastAPI：通过 configurable / context 传参，在 factory 内闭包捕获也可
                "user",
                "workspace",
                "memories",
            ),
        ),
    },
)

agent = create_deep_agent(
    model=...,
    backend=backend,
    store=store,
    checkpointer=...,
    system_prompt=...,
    interrupt_on=...,  # 见 3.5
    permissions=...,   # 见 3.6
)
```

**注意**：

- `StoreBackend` 的 `namespace` 工厂签名随 **deepagents 版本** 演进（`>=0.5.2` 为 LangGraph `Runtime`）；升级时对照官方 [Backends - namespace factories](https://docs.langchain.com/oss/python/deepagents/backends#namespace-factories)。
- **Skills / MemoryMiddleware**：若使用 `memory=[...]` 或 `skills=[...]`，官方要求 **对应文件出现在 agent 可读的 backend 路径上**；可将 `AGENTS.md` 放在 `/memories/` 下或 default State 中预置，见 [Customization - Backends](https://docs.langchain.com/oss/python/deepagents/customization#backends)。

### 3.3 与现有 `execute_code_safe` / 共享 venv 的关系

**两条路线（二选一或并存）**：

1. **以 LocalShell 为主**：代理在 `/workspace/` 下 `execute` 调用 **已激活共享 venv 的 `python`**（在 `LocalShellBackend(env=...)` 里把 `PATH`、`VIRTUAL_ENV` 指到 `resolved_shared_venv_root`），与现网 `build_sandbox_env` 策略对齐；**pip** 可用 `python -m pip` 或 shell调用（仍建议走带锁的 `run_pip_install` 工具以防并发，或文档约定仅单 worker）。
2. **保留服务层执行**：自定义 Tool 内部仍调 `execute_code_safe`，同时 **Filesystem 走 Composite**读写；适合强审计、与 Docker 模式切换。

文档推荐：**首期** LocalShell + 显式 env；**高合规** 场景 Tool 包装现有 execution。

### 3.4 LocalShellBackend：能力与安全边界（必读）

依据官方 [LocalShellBackend](https://docs.langchain.com/oss/python/deepagents/backends#localshellbackend-local-shell)：

- **能力**：在宿主上 **`subprocess.run(shell=True)`**，**无沙箱**；文件工具 cwd 为 `root_dir`，但 **命令可访问本机任意路径**。
- **适用**：本地开发、单用户、可信环境、内网工具。
- **不适用**：公网多租户 API、未鉴权流量、生产默认开启。
- **缓解**：
  - 配置 **`DEEPANALYZE_AGENT_LOCAL_SHELL=0`** 在生产关闭；关闭时用 **Sandbox** 或仅 **StateBackend + 自定义 execute Tool**。
  - **`interrupt_on`** 对敏感工具强制 HITL；限制 `execute` 频率与超时。
  - **最小 `env`**，不把宿主机 `OPENAI_API_KEY` 等传入 agent shell（与现网 `SENSITIVE_ENV_KEYS` 剥离一致）。

### 3.5 StoreBackend：跨会话记忆

- 必须 **`create_deep_agent(..., store=store)`**；`Composite` 里 `/memories/` 路由的 `StoreBackend` 与全局 `store` 配合（与官方 [CompositeBackend 示例](https://docs.langchain.com/oss/python/deepagents/backends#compositebackend-router) 一致）。
- **namespace** 至少包含 **`user_id` + `workspace_id`**（或与你们租户模型等价字段），避免跨用户泄漏。
- LangSmith Deployment 上可按文档 **省略自管 store**（平台供给）。

### 3.6 权限与 HITL（建议默认开启项）

- **`permissions`**：[Permissions](https://docs.langchain.com/oss/python/deepagents/permissions) 声明 allow/deny（例如禁止对 `/memories/**` 的 `write` 仅允许模型读，或 deny 删除敏感前缀）。
- **`interrupt_on`**：`execute`、`delete_file`、`write_file` under `/workspace/generated/` 等按产品要求配置；**HITL 必须配 checkpointer**，见 [human-in-the-loop](https://docs.langchain.com/oss/python/deepagents/human-in-the-loop)。

### 3.7 Subagent、自定义 Tools、模型

- **Subagent**：非必须；用于「调研 / 写代码」上下文隔离时，给子代理 **更窄的 `system_prompt` 与 `tools`**；主代理通过 **`task` 工具** 委派（默认中间件）。
- **自定义 `tools=[...]`**：封装「只读业务 API、带锁 pip、走 Docker 的 execute」等与 Composite并存。
- **模型**：`ChatOpenAI` / `init_chat_model` 对接现有 local/custom/HeyWhale；弱 tool 模型保留 `compat.py` 从消息抽代码块（过渡期）。

### 3.8 流式策略

- 使用 **`agent.stream(..., version="v2", subgraphs=True)`**（LangGraph ≥ 1.1），`stream_mode` 组合 **`updates` + `messages` + `custom`**：
  - **updates**：步骤与子代理进度；
  - **messages**：token、流式 tool call、tool result；
  - **custom**：在工具内 `get_stream_writer()` 上报进度（见 [Streaming - custom updates](https://docs.langchain.com/oss/python/deepagents/streaming#custom-updates)）。
- 用 **`chunk["ns"]`** 区分主代理与子代理事件，映射到前端时间线。

---

## 4. 部署模式矩阵（强制写进运维说明）

| 环境 | default路由 | `/workspace/` | `/memories/` |
|------|----------------|---------------|--------------|
| **本地开发（单用户）** | `StateBackend` | `LocalShellBackend(workspace_root)` 可开 | `StoreBackend` + `InMemoryStore` 或本地 Redis |
| **内网受控 / 单租户** | 同上 | 可开 LocalShell + 强 HITL + 审计日志 | `StoreBackend` + Redis/Postgres |
| **公网多租户生产** | `StateBackend` | **关 LocalShell**；换 **Sandbox** 或仅 **自定义 execute Tool** | `StoreBackend` + 托管 store；namespace 强制 |

---

## 5. 迁移阶段（泳道顺序）

1. **Phase 0**：依赖；`invoke` 冒烟；`CompositeBackend` 仅 `/workspace/` 用 `FilesystemBackend(virtual_mode=True)`（无 shell）验证路由。
2. **Phase 1**：接入 `LocalShellBackend` + `StoreBackend` + `StateBackend` 完整 Composite；checkpointer Sqlite；**namespace 闭包注入 user/workspace**。
3. **Phase 2**：流式 `v2` + `subgraphs`；前端工具/子代理时间线。
4. **Phase 3**：HITL + permissions；会话与 DB/Redis **双写或 ADR**（第 7 节）。
5. **Phase 4**：生产关闭 LocalShell，接入 Sandbox 或保留 Tool execute。
6. **Phase 5**：默认 Deep Agents；废弃旧流式（flag）。

---

## 6. 风险与缓解

| 风险 | 缓解 |
|------|------|
| LocalShell RCE / 数据外泄 | 生产默认关；最小 env；HITL；Sandbox |
| Store namespace 错误致串数据 | 单测 + 集成测；禁止默认 assistant共享空间 |
| 多 worker checkpointer/store 不一致 | Redis/Postgres；不用纯 MemorySaver 于生产 |
| 虚拟路径与现网 `files/` 真实布局混淆 | 文档写明：`/workspace/` 根 = `workspace_root` |

---

## 7. 会话与持久化策略（需立项时二选一）

**选项 A — 双写（稳妥）**

- Checkpointer 存完整 agent 状态；MySQL/Redis 仍存展示消息；**`/memories/`** 存长期摘要。

**选项 B — Graph 为单一事实来源（长期）**

- 读会话改为 checkpointer/投影；成本高，Phase 3 后。

---

## 8. 仓库内建议完整目录（新建 + 关键改动）

```text
chat_v2/
├── pyproject.toml                          ~ deepagents, langchain, langgraph, store 后端可选依赖
├── docs/
│   ├── vibe-kanban-optimization-tasks.md
│   └── vibe-kanban-deepagents-migration.md   ← 本文档
├── backend_app/
│   ├── settings.py                         ~ AGENT_*, STORE_*, LOCAL_SHELL flag, CHECKPOINTER_*
│   ├── app.py                              ~ 注册路由
│   ├── routers/
│   │   ├── chat.py                         ~ feature flag：Composite agent stream
│   │   └── agent.py                        + 可选 /v1/agent/stream, invoke, resume (HITL)
│   ├── services/
│   │   └── chat.py                         ~ 保留 bot_stream；委托 agent_runner
│   └── agent/
│       ├── __init__.py
│       ├── factory.py                      # create_deep_agent + CompositeBackend 组装
│       ├── backends.py                     + build_composite_backend(ctx) -> CompositeBackend
│       ├── model_factory.py
│       ├── runtime_context.py              # user_id, workspace_id, session_id, workspace_root
│       ├── graph_config.py                 # system_prompt, interrupt_on, permissions
│       ├── streaming.py                    # v2 stream适配 NDJSON/SSE
│       ├── compat.py
│       ├── tools/                          # 可选：pip_lock, docker_execute, ...
│       └── checkpoints/
│           ├── __init__.py
│           └── saver_factory.py
├── tests/
│   ├── test_composite_backend_routes.py    + 路径路由与 namespace 单测
│   ├── test_agent_factory.py
│   ├── test_agent_tools.py
│   └── test_agent_stream_smoke.py
└── frontend/
    ├── lib/agent-stream.ts
    └── components/agent-tool-timeline.tsx
```

---

## 9. Vibe Kanban 任务清单

### P0 — 安全与正确性

| ID | 标题（英文短名） | 验收要点 | 线索路径 |
|----|------------------|----------|----------|
| **T-DA-P0-01** | Add agent dependencies | uv可安装；import 无冲突 | `pyproject.toml` |
| **T-DA-P0-02** | CompositeBackend factory | `/workspace/`、`/memories/`、`default` 路由单测；长前缀优先 | `agent/backends.py` |
| **T-DA-P0-03** | Store namespace isolation | 不同 user/workspace 写入同 key 不互见 | `agent/backends.py`, `tests/` |
| **T-DA-P0-04** | LocalShell gated by flag | 生产 `DEEPANALYZE_AGENT_LOCAL_SHELL=0` 不挂载 LocalShell | `settings.py`, `factory.py` |
| **T-DA-P0-05** | Feature flag agent path | 关闭时完全旧链路 | `routers/chat.py` |

### P1 — 编排、流式、HITL

| ID | 标题 | 验收要点 | 线索路径 |
|----|------|----------|----------|
| **T-DA-P1-01** | create_deep_agent wiring | store + checkpointer + backend 一次 invoke 成功 | `agent/factory.py` |
| **T-DA-P1-02** | thread_id mapping | 与 session 对齐 | `agent/graph_config.py` |
| **T-DA-P1-03** | Stream v2 adapter | `updates`+`messages`；`ns` 区分子代理 | `agent/streaming.py` |
| **T-DA-P1-04** | HITL execute | interrupt + resume 文档与单测 | `routers/agent.py` |
| **T-DA-P1-05** | Permissions rules | deny 危险前缀或仅读 `/memories/` | `agent/graph_config.py` |

### P2 — 产品化

| ID | 标题 | 验收要点 | 线索路径 |
|----|------|----------|----------|
| **T-DA-P2-01** | Frontend stream + tool UI | 与 command-history 融合或新组件 | `frontend/` |
| **T-DA-P2-02** | Session sync ADR | 双写或投影 | `docs/` |
| **T-DA-P2-03** | Production Sandbox path | LocalShell 关时 Modal/Daytona 或 Tool execute | `agent/backends.py` |
| **T-DA-P2-04** | Deprecate legacy stream | 日程与 flag默认切换 | `services/chat.py` |

---

## 10. MCP 批量创建提示（Vibe Kanban）

在 **DeepAnalyze demo chat_v2** 中创建 Epic **DeepAgents Migration**，添加任务（标题英文，描述中文，标签 `backend` `agent`，P0 加 `p0`）：

1. **Add agent dependencies** — pyproject 增加 deepagents/langgraph/langchain 及 store 实现可选依赖。
2. **CompositeBackend factory** — StateBackend default + `/workspace/` + `/memories/` 路由与单测。
3. **Store namespace isolation** — 多租户 namespace，禁止默认共享。
4. **LocalShell feature flag** — 生产默认关闭 LocalShell；文档说明风险。
5. **Feature flag agent path** — 关闭时走旧 bot_stream。
6. **create_deep_agent wiring** — store、checkpointer、Composite一次性跑通 invoke。
7. **thread_id mapping** — 与 session/workspace 绑定。
8. **Stream v2 adapter** — NDJSON/SSE；subgraphs。
9. **HITL for execute** — interrupt_on + resume API。
10. **Filesystem permissions** — deny/allow 规则与产品一致。
11. **Frontend agent stream** — 工具与子代理时间线。
12. **Session sync ADR** — Graph vs MySQL/Redis。
13. **Production sandbox backend** — LocalShell 关闭后的执行路径。
14. **Deprecate legacy stream** — 切换计划。

**用 MCP 落到「Initial Project」**：工具顺序与可复制提示词见 [`vibe-kanban-mcp-initial-project-playbook.md`](./vibe-kanban-mcp-initial-project-playbook.md)（需在已连接 `vibe_kanban` MCP 的客户端中执行）。

---

## 11. 建议泳道顺序（排期）

1. T-DA-P0-01 → T-DA-P0-02 → T-DA-P0-03 → T-DA-P0-04 → T-DA-P0-05  
2. T-DA-P1-01 → T-DA-P1-02 → T-DA-P1-03  
3. T-DA-P1-04 → T-DA-P1-05  
4. T-DA-P2-01 → T-DA-P2-02 → T-DA-P2-03 → T-DA-P2-04

---

*文档版本：以 CompositeBackend + LocalShellBackend + StoreBackend 为推荐架构；生产务必按第 4 节矩阵关闭 LocalShell 或改用 Sandbox。*
