/**
 * Append execution prompts (from docs/vibe-kanban-deepagents-migration.md + canonical issues)
 * to DeepAgents Epic + children on Initial Project; set status In progress; nest under Epic.
 *
 * Usage: node scripts/vk-deepagents-prompts-inprogress.mjs
 */
import { EPIC, CANONICAL_CHILDREN } from "./vibe-kanban-canonical-issues.mjs";
import { withMcpSession, parseToolText, getInitialProjectId } from "./vk-mcp-client.mjs";

const STATUS_IN_PROGRESS = "In progress";

function normalizeIssues(parsed) {
  if (Array.isArray(parsed)) return parsed;
  if (parsed.issues) return parsed.issues;
  if (parsed.data?.issues) return parsed.data.issues;
  return [];
}

function stripExecPromptSection(desc) {
  if (!desc) return "";
  const re = /\n## 执行提示词[\s\S]*$/;
  const m = desc.match(re);
  if (m && m.index != null) return desc.slice(0, m.index).trimEnd();
  return desc.trimEnd();
}

function epicPrompt() {
  return `

## 执行提示词（Epic / 编排）

- **仓库**：\`chat_v2\`（本机路径以克隆为准）。
- **设计文档**：\`docs/vibe-kanban-deepagents-migration.md\`（架构 §2–§3、阶段 §5、任务 §9、泳道 §11、MCP 清单 §10）。
- **看板**：Initial Project；本 Epic 子卡 SAM-14～SAM-27对应 T-DA-P0/P1/P2。

### 泳道（§11）
1. P0：T-DA-P0-01 → … → P0-05  
2. P1：P1-01 → P1-02 → P1-03  
3. P1：P1-04 → P1-05  
4. P2：P2-01 → … → P2-04  

### Epic 层约束
- 业务鉴权仍在 FastAPI；仅在通过鉴权后构造当次 \`CompositeBackend\`。
- **LocalShell**：能力与安全边界见文档 §3.4；**生产默认关闭**（§4矩阵）。
- **Store**：\`namespace\` 必须租户隔离（user/workspace 等），禁止默认共享空间。

子卡描述内另有 **执行提示词**，可直接复制给执行代理。完成子卡后将其标 **Done** 并写验证说明。
`;
}

function childPrompt(row) {
  return `

## 执行提示词（复制给执行代理）

- **仓库**：\`chat_v2\`。
- **设计文档**：\`docs/vibe-kanban-deepagents-migration.md\`（验收 §9；Composite §3；LocalShell §3.4；部署 §4）。
- **Epic**：SAM-13 — DeepAgents Migration (CompositeBackend)

### 本卡
- **编号**：${row.docId}
- **标题**：${row.title}

### 验收与线索（看板正文）
${row.description}

### 执行约束
1. 只实现本卡范围及「线索路径」中的文件；不擅自扩大 Phase。
2. LocalShell 仅本地/可信环境；生产路径须可被 flag 关闭，见 \`DEEPANALYZE_AGENT_LOCAL_SHELL\` 与文档 §4。
3. Store /memories 路由的 namespace 必须含租户维度，避免跨用户数据。
4. 验证：相关 \`pytest\`；涉及前端则 \`frontend\` 下 \`npm run typecheck\`。
5. 收尾：将此 issue 标 **Done** 并写完成说明（改动文件 + 命令）。
`;
}

await withMcpSession(async (session) => {
  const { project_id, project_name } = await getInitialProjectId(session);
  const listRes = await session.callTool("list_issues", { project_id, limit: 400 });
  const issues = normalizeIssues(parseToolText(listRes));

  const epicIssue = issues.find((i) => (i.title || "").trim() === EPIC.title);
  if (!epicIssue?.id) {
    throw new Error(`Epic not found: ${EPIC.title} in ${project_name}`);
  }

  const epicId = epicIssue.id;
  const baseEpicDesc = stripExecPromptSection(epicIssue.description || EPIC.description);
  const epicBody = `${baseEpicDesc}${epicPrompt()}`;

  await session.callTool("update_issue", {
    issue_id: epicId,
    description: epicBody,
    status: STATUS_IN_PROGRESS,
  });

  const updates = [{ simple_id: epicIssue.simple_id, id: epicId, title: EPIC.title, ok: true }];

  for (const row of CANONICAL_CHILDREN) {
    const found = issues.find((i) => (i.title || "").trim() === row.title);
    if (!found?.id) {
      console.error("MISSING issue for title:", row.title, row.docId);
      updates.push({ docId: row.docId, title: row.title, ok: false, error: "not found" });
      continue;
    }

    const base = stripExecPromptSection(found.description || row.description);
    const merged = `${base}${childPrompt(row)}`;

    await session.callTool("update_issue", {
      issue_id: found.id,
      description: merged,
      status: STATUS_IN_PROGRESS,
      parent_issue_id: epicId,
    });

    updates.push({
      simple_id: found.simple_id,
      id: found.id,
      docId: row.docId,
      title: row.title,
      ok: true,
    });
  }

  console.log(JSON.stringify({ project_name, project_id, status: STATUS_IN_PROGRESS, updates }, null, 2));
});
