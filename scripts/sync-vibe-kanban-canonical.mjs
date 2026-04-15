/**
 * Update existing Vibe Kanban issues to match docs/vibe-kanban-deepagents-migration.md §9
 * (titles, descriptions with T-DA ids, priorities).
 *
 *   set NO_PROXY=127.0.0.1,localhost
 *   node scripts/sync-vibe-kanban-canonical.mjs
 *
 * Matches issues by current title (canonical title or any alias).
 */
import { spawn } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import * as os from "node:os";
import { EPIC, CANONICAL_CHILDREN } from "./vibe-kanban-canonical-issues.mjs";

const PROJECT_NAME = process.env.VK_PROJECT_NAME || "Initial Project";

function findMcpBinary() {
  const binRoot = path.join(os.homedir(), ".vibe-kanban", "bin");
  if (!fs.existsSync(binRoot)) return null;
  const dirs = fs.readdirSync(binRoot, { withFileTypes: true }).filter((d) => d.isDirectory());
  const candidates = [];
  for (const d of dirs) {
    const win = path.join(binRoot, d.name, "windows-x64", "vibe-kanban-mcp.exe");
    const unix = path.join(binRoot, d.name, "linux-x64", "vibe-kanban-mcp");
    const darwin = path.join(binRoot, d.name, "darwin-x64", "vibe-kanban-mcp");
    for (const p of [win, unix, darwin]) {
      if (fs.existsSync(p)) candidates.push(p);
    }
  }
  if (candidates.length) return candidates.sort().at(-1);
  const flat = path.join(binRoot, "vibe-kanban-mcp.exe");
  if (fs.existsSync(flat)) return flat;
  return null;
}

function encodeLine(obj) {
  return JSON.stringify(obj) + "\n";
}

class McpSession {
  constructor(proc) {
    this.proc = proc;
    this.buf = "";
    this.nextId = 1;
    this.pending = new Map();
    this.proc.stdout.on("data", (chunk) => this.onData(chunk));
    this.proc.stderr.on("data", (c) => process.stderr.write(c));
  }

  onData(chunk) {
    this.buf += chunk.toString("utf8");
    let idx;
    while ((idx = this.buf.indexOf("\n")) >= 0) {
      const line = this.buf.slice(0, idx).trim();
      this.buf = this.buf.slice(idx + 1);
      if (!line) continue;
      let msg;
      try {
        msg = JSON.parse(line);
      } catch {
        continue;
      }
      if (msg.id === undefined) continue;
      if (this.pending.has(msg.id)) {
        const { resolve } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        resolve(msg);
      }
    }
  }

  request(method, params) {
    const id = this.nextId++;
    const payload = { jsonrpc: "2.0", id, method, params };
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.proc.stdin.write(encodeLine(payload));
      setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error(`timeout ${method} id=${id}`));
        }
      }, 120_000).unref?.();
    });
  }

  notify(method, params) {
    this.proc.stdin.write(encodeLine({ jsonrpc: "2.0", method, params }));
  }

  async callTool(name, args) {
    const res = await this.request("tools/call", { name, arguments: args || {} });
    if (res.error) throw new Error(res.error.message || JSON.stringify(res.error));
    return res.result;
  }
}

function parseToolText(result) {
  const text = result?.content?.find((c) => c.type === "text")?.text;
  if (!text) throw new Error("tool returned no text: " + JSON.stringify(result));
  return JSON.parse(text);
}

function normalizeIssuesPayload(parsed) {
  if (Array.isArray(parsed)) return parsed;
  if (parsed.issues) return parsed.issues;
  if (parsed.data?.issues) return parsed.data.issues;
  return [];
}

function matchesRow(issueTitle, row) {
  const t = (issueTitle || "").trim();
  if (t === row.title) return true;
  for (const a of row.aliases || []) {
    if (t === a) return true;
  }
  return false;
}

async function main() {
  const exe = findMcpBinary();
  if (!exe) {
    console.error("vibe-kanban-mcp not found.");
    process.exit(1);
  }
  const proc = spawn(exe, [], { stdio: ["pipe", "pipe", "pipe"], env: { ...process.env } });
  const session = new McpSession(proc);

  const init = await session.request("initialize", {
    protocolVersion: "2024-11-05",
    capabilities: {},
    clientInfo: { name: "chat-v2-sync-vk", version: "1.0.0" },
  });
  if (init.error) throw new Error(JSON.stringify(init.error));
  session.notify("notifications/initialized", {});

  const orgRes = await session.callTool("list_organizations", {});
  const orgPayload = parseToolText(orgRes);
  const orgs = Array.isArray(orgPayload) ? orgPayload : orgPayload.organizations;
  const organization_id = orgs[0].id;

  const projRes = await session.callTool("list_projects", { organization_id });
  const projPayload = parseToolText(projRes);
  const projects = Array.isArray(projPayload) ? projPayload : projPayload.projects;
  let project = projects.find((p) => (p.name || "").trim() === PROJECT_NAME);
  if (!project) project = projects[0];
  const project_id = project.id;
  console.error("Project:", project.name, project_id);

  const listRes = await session.callTool("list_issues", { project_id });
  const listPayload = parseToolText(listRes);
  const issues = normalizeIssuesPayload(listPayload);
  console.error("Listed issues:", issues.length);

  const updates = [];

  const epicIssue = issues.find((i) => (i.title || "").trim() === EPIC.title);
  if (epicIssue?.id) {
    await session.callTool("update_issue", {
      issue_id: epicIssue.id,
      title: EPIC.title,
      description: EPIC.description,
      priority: EPIC.priority,
    });
    updates.push({ id: epicIssue.id, action: "epic updated" });
    console.error("Updated Epic:", epicIssue.id);
  } else {
    console.error("Epic not found by exact title — skip epic update");
  }

  for (const row of CANONICAL_CHILDREN) {
    const found = issues.find((i) => matchesRow(i.title, row));
    if (!found?.id) {
      console.error("No match for", row.docId, row.title);
      continue;
    }
    await session.callTool("update_issue", {
      issue_id: found.id,
      title: row.title,
      description: row.description,
      priority: row.priority,
    });
    updates.push({ id: found.id, docId: row.docId, title: row.title });
    console.error("Updated:", row.docId, found.id, row.title);
  }

  console.log(JSON.stringify({ project_id, updated: updates.length, updates }, null, 2));
  proc.kill();
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
