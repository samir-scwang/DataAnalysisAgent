# Vibe Kanban — DeepAnalyze chat_v2 优化任务板

基于当前 **User → Workspace → Session**、Redis会话、MySQL 元数据、legacy/v1 双路径与 adopt 流程的现状，将后续优化拆为可独立验收的任务。  
在 Vibe Kanban 中：可用 **「Create Task」** 逐条录入，或将文末 **「MCP 批量创建提示」** 交给已配置 `vibe_kanban` MCP 的客户端生成任务。

**建议标签**：`backend` `frontend` `security` `reliability` `perf` `dx`  
**建议优先级**：P0 = 安全/正确性；P1 = 多实例与规模；P2 = 体验与工程卫生

---

## P0 — 安全与信任边界

### T-P0-01 Legacy 公开路由收紧

- **描述**：`/workspace/*`、`/sessions/*` 等无 JWT 路径在生产环境风险高。
- **验收**：明确策略三选一并在代码/文档落地：（1）仅绑定 localhost/内网；（2）网关鉴权；（3）feature flag 关闭 legacy。默认 Docker/生产禁用或要求 API Key。
- **线索**：`backend_app/routers/workspace.py`、`backend_app/routers/sessions.py`、`backend_app/app.py`中间件。

### T-P0-02 执行与导出配额

- **描述**：防止单 workspace 磁盘与 CPU 滥用。
- **验收**：可配置的单文件上限、workspace 总用量估算或硬上限；超限时 413/507与清晰错误码；单测覆盖。
- **线索**：`backend_app/services/workspace.py`、`execution.py`、`exporter.py`。

### T-P0-03 Adopt / 文件拷贝安全策略
- **描述**：`adopt-legacy-session` 整树拷贝需明确符号链接、异常大文件、路径穿越（源已在 session 根内，再审计一层）。
- **验收**：对 symlink 跳过或安全解析；可选 `--dry-run` 或返回将拷贝的统计；文档说明不回写 legacy 目录。
- **线索**：`backend_app/services/legacy_adopt.py`。

---

## P1 — 多进程正确性与可靠性

### T-P1-01 Workspace 级 pip/env 分布式锁
- **描述**：当前 `threading.Lock` 无法跨 uvicorn worker；磁盘 lock 已有但需与「忙」语义统一。
- **验收**：两 worker 并发 `pip install` 时仅一个成功，另一个 **409 WORKSPACE_ENV_BUSY**；stale lock 仍可恢复；集成测或脚本验证。
- **线索**：`backend_app/services/sandbox_env.py`。

### T-P1-02 结构化日志与 request关联
- **描述**： adopt、pip、execute、路径拒绝等打统一 JSON 字段。
- **验收**：关键路径日志含 `request_id`、`user_id`、`workspace_id`、`session_id`（允许脱敏）；本地可 grep 串联一次请求。
- **线索**：`backend_app/app.py`、各 router/service。

### T-P1-03 迁移 Ledger（可选生产）
- **描述**：PRD 中的 `.omx/migrations/workspace-backfill-ledger.jsonl` 与 adopt 联动。
- **验收**：adopt 或批量迁移 append 一行 JSON；含 `legacy_session_id`、`workspace_id`、`status`、`migrated_at`；失败可重放文档化。
- **线索**：`backend_app/services/legacy_adopt.py`、新 `ledger.py`。

---

## P1 — 性能与规模

### T-P1-04 文件列表与树：避免全量 rglob
- **描述**：大 workspace 下列文件/树延迟高。
- **验收**：默认只枚举约定目录（如 `files/`、`generated/`、`artifacts/`）或带 mtime 缓存；性能对比基线（文档记录）；不破现有 API 形状。
- **线索**：`backend_app/services/workspace.py`、v1 files/tree路由。

### T-P1-05 Redis 会话：分页或裁剪策略
- **描述**：单会话消息无限增长影响加载与内存。
- **验收**：API 或内部读取支持分页/截断；与前端加载策略一致；文档说明保留策略（按条数/按时间）。
- **线索**：`backend_app/services/session_store.py`、`workspace_session_store.py`、前端 `three-panel-interface`。

---

## P2 — 前端体验与部署

### T-P2-01 Next 同源代理 v1 工作区 API（可选）
- **描述**：减少浏览器直连 `NEXT_PUBLIC_BACKEND_URL` 的 CORS/混源问题。
- **验收**：`/v1/workspaces/*` 经 Next rewrites 到后端；下载/预览在部署文档中说明；本地与 Docker 各验证一次。
- **线索**：`frontend/next.config.mjs`。

### T-P2-02 Adopt UX：进度与冲突策略
- **描述**：导入时展示进度；文件名冲突时覆盖/跳过/重命名策略可选。
- **验收**：UI 文案与后端行为一致；失败可重试且不产生半导入 workspace（或文档如何清理）。
- **线索**：`frontend/components/three-panel-interface.tsx`、`legacy_adopt.py`。

### T-P2-03 命令历史：过滤与跳转
- **描述**：对话区命令卡片支持按类型过滤、跳转到生成脚本文件。
- **验收**：与设计稿/PRD「typed command-history」一致；至少一种过滤方式；链接可用 v1 download/preview。
- **线索**：`command-history-timeline.tsx`、`list_command_events`。

---

## P2 — 工程卫生

### T-P2-04 关闭前端 `ignoreBuildErrors`
- **描述**：`next.config` 中 `typescript.ignoreBuildErrors` 长期掩盖问题。
- **验收**：改为 `false`；`npm run check` / `build` 无错误；CI 强制。
- **线索**：`frontend/next.config.mjs`。

### T-P2-05 Redis 客户端注入式生命周期
- **描述**：减少全局 `_redis_client` + conftest 补丁依赖。
- **验收**：测试可通过依赖覆盖 Redis；生产行为不变；`tests/conftest.py` 可简化或保留为双保险。
- **线索**：`backend_app/services/session_store.py`、`app` lifespan。

### T-P2-06 API 契约测试
- **描述**：防止 v1 与 `frontend/lib/workspaces.ts` 漂移。
- **验收**：最小集合：list workspaces 包装、`events`、adopt、generated、execute；schemathesis 或手写契约测。
- **线索**：`tests/`、OpenAPI 若已生成则绑定。

---

## MCP 批量创建提示（粘贴到已配置 Vibe Kanban MCP 的会话）

请在本项目 **DeepAnalyze demo chat_v2** 的 Kanban 中创建以下独立任务（每条一个 Task，标题用英文短名，描述用中文）：

1. **Tighten legacy public routes** — 收紧 `/workspace/*` 与 `/sessions/*` 在生产环境的暴露面（localhost/网关鉴权/feature flag），并更新部署说明。
2. **Workspace quotas** — 为上传/导出/执行增加可配置配额与明确 HTTP 错误码，并补充测试。
3. **Harden adopt file copy** — 审计 adopt 拷贝：symlink、大文件、统计与 dry-run；文档说明不回写 legacy。
4. **Distributed pip env lock** — 用文件锁或 Redis 锁实现跨 worker 的 workspace env 互斥，保持 409 busy语义，附双 worker 验证步骤。
5. **Structured logging** — 在 adopt/pip/execute/路径校验等路径输出带 request_id 的结构化日志。
6. **Migration ledger** — 实现 adopt/backfill 的 append-only ledger 文件与字段约定。
7. **Faster workspace file listing** — 限制枚举范围或加缓存，避免大目录全量 rglob。
8. **Redis session pagination** — 为会话消息增加分页或裁剪策略，并与前端对齐。
9. **Next rewrites for v1** — 可选：通过 Next 代理 `/v1/workspaces` 简化前后端同源部署。
10. **Adopt UX conflicts** — 导入进度与文件冲突策略（覆盖/跳过/重命名）。
11. **Command history UX** — 命令历史过滤与跳转到生成脚本。
12. **Remove ignoreBuildErrors** — 修复类型错误并关闭 Next `ignoreBuildErrors`。
13. **Injectable Redis client** — 重构 session_store Redis 为可注入，简化测试。
14. **API contract tests** — 为关键 v1 接口增加契约/回归测试。

创建时：为 P0 任务加标签 `security` 或 `p0`；为性能任务加 `perf`；为前端加 `frontend`。

---

## 建议泳道顺序（人工排期）

1. T-P0-01 → T-P0-02 → T-P0-03  
2. T-P1-01 → T-P1-02  
3. T-P1-04 → T-P1-05  
4. T-P2-04 → T-P2-05 → T-P2-06  
5. 其余 P2 按产品排期穿插

---

*生成说明：任务与优先级映射自对 `chat_v2` 代码与 PRD 的复盘；可在 Vibe Kanban 中按项目实际情况增删子任务或拆分为更小 PR。*
