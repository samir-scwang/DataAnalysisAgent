import type { CommandHistoryEvent } from "@/lib/workspaces";

export interface CommandHistoryMessageLike {
  id: string;
  sender: "user" | "ai";
  content: string;
  timestamp: string | Date;
}

const EXECUTE_RESULT_PREFIX = "# Execute Result\n";

function normalizeTimestamp(value: string | Date) {
  return value instanceof Date ? value.toISOString() : new Date(value).toISOString();
}

export function inferCommandHistoryFromMessages(
  messages: CommandHistoryMessageLike[]
): CommandHistoryEvent[] {
  const events: CommandHistoryEvent[] = [];

  messages.forEach((message) => {
    if (message.sender === "ai") {
      const codeMatches = [...message.content.matchAll(/<Code>([\s\S]*?)<\/Code>/g)];
      codeMatches.forEach((match, index) => {
        const commandText = String(match[1] || "").trim();
        if (!commandText) return;
        events.push({
          event_id: `${message.id}-code-${index}`,
          event_type: "script_generated",
          command_kind: "python",
          command_text: commandText,
          status: "prepared",
          started_at: normalizeTimestamp(message.timestamp),
          metadata_json: JSON.stringify({ source: "message-code" }),
        });
      });
    }

    if (message.sender === "user" && message.content.startsWith(EXECUTE_RESULT_PREFIX)) {
      const resultText = message.content.slice(EXECUTE_RESULT_PREFIX.length).trim();
      events.push({
        event_id: `${message.id}-execute-result`,
        event_type: "command_finished",
        command_kind: "python",
        command_text: "Python execution result",
        status: /traceback|error|failed/i.test(resultText) ? "failed" : "completed",
        stdout_excerpt: resultText,
        started_at: normalizeTimestamp(message.timestamp),
        finished_at: normalizeTimestamp(message.timestamp),
        metadata_json: JSON.stringify({ source: "execute-result" }),
      });
    }
  });

  return events.sort((a, b) => {
    const left = new Date(a.started_at || 0).getTime();
    const right = new Date(b.started_at || 0).getTime();
    return left - right;
  });
}
