export type AgentEvent =
  | {
      kind: "tool";
      id: string;
      name: string;
      status?: "started" | "completed" | "failed";
      summary?: string;
      input?: unknown;
      output?: unknown;
      ts?: string;
    }
  | {
      kind: "subagent";
      id: string;
      name: string;
      status?: "started" | "completed" | "failed" | "message";
      summary?: string;
      ts?: string;
      namespace?: string;
    }
  | {
      kind: "approval";
      id: string;
      title?: string;
      status: "pending" | "approved" | "rejected";
      prompt?: string;
      ts?: string;
    };

export type ParsedStreamLine =
  | { type: "ignore" }
  | { type: "text_delta"; delta: string }
  | { type: "agent_event"; event: AgentEvent };

function safeJsonParse(value: string): unknown {
  try {
    return JSON.parse(value);
  } catch {
    return null;
  }
}

function normalizeSseLine(line: string): string {
  const trimmed = line.trim();
  if (!trimmed) return "";
  if (trimmed === "data: [DONE]" || trimmed === "[DONE]") return "";
  if (trimmed.startsWith("data:")) return trimmed.slice("data:".length).trim();
  return trimmed;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

// Accept both the legacy OpenAI-ish chunk envelope and a simple agent-event envelope.
export function parseChatStreamLine(rawLine: string): ParsedStreamLine {
  const normalized = normalizeSseLine(rawLine);
  if (!normalized) return { type: "ignore" };

  const parsed = safeJsonParse(normalized);
  if (!isRecord(parsed)) return { type: "ignore" };

  // Legacy: {"choices":[{"delta":{"content":"..."}}]}
  const choices = parsed.choices;
  if (Array.isArray(choices) && choices.length) {
    const delta = (choices[0] as any)?.delta?.content;
    if (typeof delta === "string" && delta.length) {
      return { type: "text_delta", delta };
    }
  }

  // Agent events: tolerate a few common shapes.
  // Shape A: {"type":"agent_event","event":{...}} or {"kind":"tool",...}
  const container =
    (typeof parsed.type === "string" && parsed.type === "agent_event" && isRecord(parsed.event)
      ? (parsed.event as Record<string, unknown>)
      : parsed) as Record<string, unknown>;

  const kindRaw = container.kind ?? container.event_kind ?? container.eventType ?? container.type;
  const kind = typeof kindRaw === "string" ? kindRaw : "";

  if (kind === "tool" || kind === "tool_call" || kind === "tool_result") {
    const id = String(container.id ?? container.event_id ?? container.tool_call_id ?? crypto.randomUUID());
    const name = String(container.name ?? container.tool_name ?? container.tool ?? "tool");
    const status = container.status as any;
    return {
      type: "agent_event",
      event: {
        kind: "tool",
        id,
        name,
        status:
          status === "started" || status === "completed" || status === "failed"
            ? status
            : kind === "tool_call"
              ? "started"
              : kind === "tool_result"
                ? "completed"
                : undefined,
        summary: typeof container.summary === "string" ? container.summary : undefined,
        input: container.input ?? container.args,
        output: container.output ?? container.result,
        ts: typeof container.ts === "string" ? container.ts : undefined,
      },
    };
  }

  if (kind === "subagent" || kind === "sub_agent" || kind === "subgraph") {
    const id = String(container.id ?? container.event_id ?? crypto.randomUUID());
    const name = String(container.name ?? container.agent_name ?? container.ns ?? "subagent");
    const status = container.status as any;
    return {
      type: "agent_event",
      event: {
        kind: "subagent",
        id,
        name,
        status:
          status === "started" ||
          status === "completed" ||
          status === "failed" ||
          status === "message"
            ? status
            : undefined,
        summary: typeof container.summary === "string" ? container.summary : undefined,
        namespace: typeof container.ns === "string" ? container.ns : undefined,
        ts: typeof container.ts === "string" ? container.ts : undefined,
      },
    };
  }

  if (kind === "approval" || kind === "hitl" || kind === "interrupt") {
    const id = String(container.id ?? container.event_id ?? container.approval_id ?? crypto.randomUUID());
    const statusRaw = container.status ?? container.state;
    const status =
      statusRaw === "approved" || statusRaw === "rejected" || statusRaw === "pending"
        ? statusRaw
        : "pending";
    return {
      type: "agent_event",
      event: {
        kind: "approval",
        id,
        title: typeof container.title === "string" ? container.title : undefined,
        status,
        prompt:
          typeof container.prompt === "string"
            ? container.prompt
            : typeof container.message === "string"
              ? container.message
              : undefined,
        ts: typeof container.ts === "string" ? container.ts : undefined,
      },
    };
  }

  return { type: "ignore" };
}

