/**
 * One-shot MCP client for local vibe-kanban-mcp (newline-delimited JSON on stdio).
 * Creates Epic + child issues on "Initial Project" (or VK_PROJECT_NAME).
 *
 * Prerequisites: Vibe Kanban app running locally (logged in).
 *
 *   set NO_PROXY=127.0.0.1,localhost
 *   node scripts/push-vibe-kanban-issues.mjs
 *
 * Optional: VK_PROJECT_NAME=MyProject VK_SKIP_EPIC=1
 */
import { spawn } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import * as os from "node:os";
import { EPIC, CANONICAL_CHILDREN } from "./vibe-kanban-canonical-issues.mjs";

const PROJECT_NAME = process.env.VK_PROJECT_NAME || "Initial Project";
const SKIP_EPIC = process.env.VK_SKIP_EPIC === "1";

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
    proc.on("close", (code) => {
      for (const [, { reject }] of this.pending) {
        reject(new Error("mcp exited " + code));
      }
    });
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
      if (msg.method === "notifications/message" || msg.method === "ping") continue;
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
          reject(new Error(`timeout waiting for ${method} id=${id}`));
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
  try {
    return JSON.parse(text);
  } catch {
    throw new Error("tool text is not JSON: " + text.slice(0, 500));
  }
}

function extractIssueId(parsed) {
  return (
    parsed.issue_id ||
    parsed.id ||
    parsed.issue?.id ||
    parsed.data?.id ||
    parsed.data?.issue_id
  );
}

async function main() {
  const exe = findMcpBinary();
  if (!exe) {
    console.error("vibe-kanban-mcp not found under ~/.vibe-kanban/bin — launch Vibe Kanban once to download it.");
    process.exit(1);
  }
  console.error("Using MCP binary:", exe);

  const proc = spawn(exe, [], {
    stdio: ["pipe", "pipe", "pipe"],
    env: { ...process.env },
  });

  const session = new McpSession(proc);

  const init = await session.request("initialize", {
    protocolVersion: "2024-11-05",
    capabilities: {},
    clientInfo: { name: "chat-v2-push-issues", version: "1.0.0" },
  });
  if (init.error) throw new Error(JSON.stringify(init.error));
  session.notify("notifications/initialized", {});

  const orgRes = await session.callTool("list_organizations", {});
  const orgPayload = parseToolText(orgRes);
  const orgs = Array.isArray(orgPayload) ? orgPayload : orgPayload.organizations;
  if (!orgs?.length) throw new Error("No organizations — log into Vibe Kanban.");
  const organization_id = orgs[0].id;
  console.error("Organization:", orgs[0].name, organization_id);

  const projRes = await session.callTool("list_projects", { organization_id });
  const projPayload = parseToolText(projRes);
  const projects = Array.isArray(projPayload) ? projPayload : projPayload.projects;
  if (!projects?.length) throw new Error("No projects — create Initial Project in UI.");
  let project = projects.find((p) => (p.name || "").trim() === PROJECT_NAME);
  if (!project) project = projects[0];
  const project_id = project.id;
  console.error("Project:", project.name, project_id);

  let parent_issue_id = null;
  if (!SKIP_EPIC) {
    const epicRes = await session.callTool("create_issue", {
      project_id,
      title: EPIC.title,
      description: EPIC.description,
      priority: EPIC.priority,
    });
    const epicParsed = parseToolText(epicRes);
    parent_issue_id = extractIssueId(epicParsed);
    if (!parent_issue_id) {
      console.error("Epic create response:", JSON.stringify(epicParsed));
      throw new Error("Could not parse Epic issue id");
    }
    console.error("Created Epic:", parent_issue_id);
  }

  const created = [];
  for (const row of CANONICAL_CHILDREN) {
    const args = {
      project_id,
      title: row.title,
      description: row.description,
      priority: row.priority,
    };
    if (parent_issue_id) args.parent_issue_id = parent_issue_id;
    const r = await session.callTool("create_issue", args);
    const parsed = parseToolText(r);
    const id = extractIssueId(parsed);
    created.push({ id, docId: row.docId, title: row.title });
    console.error("Created:", id, row.docId, row.title);
  }

  console.log(JSON.stringify({ organization_id, project_id, epic_id: parent_issue_id, issues: created }, null, 2));
  proc.kill();
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
