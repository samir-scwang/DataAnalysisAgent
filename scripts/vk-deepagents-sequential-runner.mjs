#!/usr/bin/env node
/**
 * 按设计文档 §11 顺序推进 DeepAgents 子任务（SAM-14 → SAM-27）。
 *
 * - 默认：连接 Vibe Kanban MCP；每一步将当前卡标为 In progress，你本地改完后按 Enter 标 Done 并进入下一项。
 *
 * Usage:
 *   node scripts/vk-deepagents-sequential-runner.mjs
 *   node scripts/vk-deepagents-sequential-runner.mjs --dry-run
 *   node scripts/vk-deepagents-sequential-runner.mjs --no-mcp
 *   node scripts/vk-deepagents-sequential-runner.mjs --from SAM-16
 *   node scripts/vk-deepagents-sequential-runner.mjs --skip-done # 若当前卡在 VK 已是 Done 则自动跳过
 *
 * 环境：需本机 vibe-kanban-mcp 可用（见 vk-mcp-client.mjs）；与 playbook 一致可设 NO_PROXY 含 localhost。
 */
import * as readline from "node:readline/promises";
import { stdin as input, stdout as output } from "node:process";
import { EPIC, CANONICAL_CHILDREN } from "./vibe-kanban-canonical-issues.mjs";
import { withMcpSession, parseToolText, getInitialProjectId } from "./vk-mcp-client.mjs";

const STATUS_DOING = "In progress";
const STATUS_DONE = "Done";

const SAM_START = 14;

function normalizeIssues(parsed) {
  if (Array.isArray(parsed)) return parsed;
  if (parsed.issues) return parsed.issues;
  if (parsed.data?.issues) return parsed.data.issues;
  return [];
}

function parseArgs(argv) {
  const flags = {
    dryRun: false,
    noMcp: false,
    skipDone: false,
    noMarkDone: false,
    epicInProgress: true,
    fromSimpleId: null,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--dry-run") flags.dryRun = true;
    else if (a === "--no-mcp") flags.noMcp = true;
    else if (a === "--skip-done") flags.skipDone = true;
    else if (a === "--no-mark-done") flags.noMarkDone = true;
    else if (a === "--no-epic-update") flags.epicInProgress = false;
    else if (a === "--from") {
      const v = argv[i + 1];
      if (v) {
        flags.fromSimpleId = v.trim().toUpperCase();
        i++;
      }
    } else if (a.startsWith("--from=")) flags.fromSimpleId = a.slice("--from=".length).trim().toUpperCase();
  }
  return flags;
}

/** @returns {{ simple_id: string, docId: string, title: string, row: (typeof CANONICAL_CHILDREN)[0] }[]} */
function buildOrderedSteps() {
  return CANONICAL_CHILDREN.map((row, i) => ({
    simple_id: `SAM-${SAM_START + i}`,
    docId: row.docId,
    title: row.title,
    row,
  }));
}

function findStartIndex(steps, fromSimpleId) {
  if (!fromSimpleId) return 0;
  const idx = steps.findIndex((s) => s.simple_id === fromSimpleId);
  if (idx < 0) throw new Error(`--from: unknown id ${fromSimpleId} (expected SAM-14 … SAM-27)`);
  return idx;
}

async function main() {
  const argv = process.argv.slice(2);
  const flags = parseArgs(argv);
  const steps = buildOrderedSteps();

  if (steps.length !== 14) {
    console.error("Expected 14 canonical children; got", steps.length);
    process.exit(1);
  }

  let startIdx = 0;
  try {
    if (flags.fromSimpleId) startIdx = findStartIndex(steps, flags.fromSimpleId);
  } catch (e) {
    console.error(e.message);
    process.exit(1);
  }

  console.log("DeepAgents 顺序（§11）：");
  for (let i = 0; i < steps.length; i++) {
    const m = i < startIdx ? " (跳过)" : "";
    console.log(`  ${i + 1}. ${steps[i].simple_id} ${steps[i].docId} — ${steps[i].title}${m}`);
  }
  console.log("");

  if (flags.dryRun) {
    console.log("--dry-run：不连接 MCP、不交互。");
    return;
  }

  const runInteractive = async (session, issueBySimple) => {
    const epicIssue = issueBySimple.get("SAM-13");
    if (flags.epicInProgress && epicIssue?.id && !flags.noMcp) {
      await session.callTool("update_issue", {
        issue_id: epicIssue.id,
        status: STATUS_DOING,
      });
      console.log(`Epic ${EPIC.title} → ${STATUS_DOING}\n`);
    }

    const rl = readline.createInterface({ input, output });

    for (let i = startIdx; i < steps.length; i++) {
      const step = steps[i];
      const issue = issueBySimple.get(step.simple_id);
      if (!issue?.id) {
        console.error(`找不到 ${step.simple_id}，跳过`);
        continue;
      }

      if (flags.skipDone && (issue.status === STATUS_DONE || issue.status === "Done")) {
        console.log(`[skip] ${step.simple_id} 已是 Done，跳过。\n`);
        continue;
      }

      if (!flags.noMcp) {
        await session.callTool("update_issue", {
          issue_id: issue.id,
          status: STATUS_DOING,
        });
      }

      console.log("────────────────────────────────────────");
      console.log(`当前：${step.simple_id}  ${step.docId}`);
      console.log(`标题：${step.title}`);
      console.log(`设计：docs/vibe-kanban-deepagents-migration.md`);
      console.log("────────────────────────────────────────");
      console.log("在仓库中完成本卡后：");
      console.log("  Enter     → 将本卡在 VK 标为 Done，进入下一项");
      console.log("  s + Enter → 不改 VK 状态，进入下一项");
      console.log("  q + Enter → 退出（当前卡保持 In progress）");
      console.log("");

      const ans = (await rl.question("> ")).trim().toLowerCase();
      if (ans === "q") {
        console.log("已退出。");
        break;
      }

      if (!flags.noMcp && ans !== "s" && !flags.noMarkDone) {
        await session.callTool("update_issue", {
          issue_id: issue.id,
          status: STATUS_DONE,
        });
        console.log(`→ ${step.simple_id} 已标为 ${STATUS_DONE}\n`);
      } else if (flags.noMarkDone) {
        console.log("→ --no-mark-done：未更新 VK 状态\n");
      } else {
        console.log("→ 已跳过 VK Done\n");
      }
    }

    rl.close();
  };

  if (flags.noMcp) {
    const fakeMap = new Map(steps.map((s) => [s.simple_id, { id: null, status: null }]));
    fakeMap.set("SAM-13", { id: null, status: null });
    console.log("--no-mcp：仅交互，不写看板。\n");
    const rl = readline.createInterface({ input, output });
    for (let i = startIdx; i < steps.length; i++) {
      const step = steps[i];
      console.log(`\n[${i + 1}/${steps.length}] ${step.simple_id} — ${step.title}`);
      const ans = (await rl.question("完成后 Enter 继续，q 退出 > ")).trim().toLowerCase();
      if (ans === "q") break;
    }
    rl.close();
    return;
  }

  await withMcpSession(async (session) => {
    const { project_id } = await getInitialProjectId(session);
    const listRes = await session.callTool("list_issues", { project_id, limit: 400 });
    const issues = normalizeIssues(parseToolText(listRes));
    const issueBySimple = new Map(issues.map((x) => [String(x.simple_id || "").toUpperCase(), x]));

    for (const step of steps) {
      if (!issueBySimple.has(step.simple_id)) {
        console.warn("警告：看板上缺少", step.simple_id, step.title);
      }
    }

    await runInteractive(session, issueBySimple);
  });
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
