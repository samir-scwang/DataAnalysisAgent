/**
 * Minimal newline-JSON MCP stdio client for vibe-kanban-mcp.
 */
import { spawn } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import * as os from "node:os";

export function findMcpBinary() {
  const binRoot = path.join(os.homedir(), ".vibe-kanban", "bin");
  if (!fs.existsSync(binRoot)) return null;
  const dirs = fs.readdirSync(binRoot, { withFileTypes: true }).filter((d) => d.isDirectory());
  const candidates = [];
  for (const d of dirs) {
    for (const p of [
      path.join(binRoot, d.name, "windows-x64", "vibe-kanban-mcp.exe"),
      path.join(binRoot, d.name, "linux-x64", "vibe-kanban-mcp"),
      path.join(binRoot, d.name, "darwin-x64", "vibe-kanban-mcp"),
    ]) {
      if (fs.existsSync(p)) candidates.push(p);
    }
  }
  if (candidates.length) return candidates.sort().at(-1);
  const flat = path.join(binRoot, "vibe-kanban-mcp.exe");
  return fs.existsSync(flat) ? flat : null;
}

function encodeLine(obj) {
  return JSON.stringify(obj) + "\n";
}

export class McpSession {
  constructor(proc) {
    this.proc = proc;
    this.buf = "";
    this.nextId = 1;
    this.pending = new Map();
    this.proc.stdout.on("data", (c) => this.onData(c));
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
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.proc.stdin.write(encodeLine({ jsonrpc: "2.0", id, method, params }));
      setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error(`timeout ${method} ${id}`));
        }
      }, 180_000).unref?.();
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

export function parseToolText(result) {
  const text = result?.content?.find((c) => c.type === "text")?.text;
  if (!text) throw new Error("no text: " + JSON.stringify(result));
  return JSON.parse(text);
}

export async function withMcpSession(fn) {
  const exe = findMcpBinary();
  if (!exe) throw new Error("vibe-kanban-mcp not found");
  const proc = spawn(exe, [], { stdio: ["pipe", "pipe", "pipe"], env: { ...process.env } });
  const session = new McpSession(proc);
  const init = await session.request("initialize", {
    protocolVersion: "2024-11-05",
    capabilities: {},
    clientInfo: { name: "vk-mcp-client", version: "1.0.0" },
  });
  if (init.error) throw new Error(JSON.stringify(init.error));
  session.notify("notifications/initialized", {});
  try {
    return await fn(session);
  } finally {
    proc.kill();
  }
}

export async function getInitialProjectId(session) {
  const orgRes = await session.callTool("list_organizations", {});
  const orgPayload = parseToolText(orgRes);
  const orgs = Array.isArray(orgPayload) ? orgPayload : orgPayload.organizations;
  const organization_id = orgs[0].id;
  const projRes = await session.callTool("list_projects", { organization_id });
  const projPayload = parseToolText(projRes);
  const projects = Array.isArray(projPayload) ? projPayload : projPayload.projects;
  const project = projects.find((p) => (p.name || "").trim() === "Initial Project") || projects[0];
  return { organization_id, project_id: project.id, project_name: project.name };
}
