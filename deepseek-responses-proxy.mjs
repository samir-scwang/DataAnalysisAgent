import express from "express";
import crypto from "crypto";
import {
  gunzipSync,
  inflateSync,
  brotliDecompressSync,
} from "node:zlib";
import { decompress as zstdDecompress } from "zstdify/decompress";

const app = express();

const PORT = Number(process.env.PORT || 8787);
const DEEPSEEK_BASE_URL = process.env.DEEPSEEK_BASE_URL || "https://api.deepseek.com";
const DEEPSEEK_API_KEY = process.env.DEEPSEEK_API_KEY;

if (!DEEPSEEK_API_KEY) {
  console.error("Missing DEEPSEEK_API_KEY");
  process.exit(1);
}

const responseStore = new Map();

function nowSec() {
  return Math.floor(Date.now() / 1000);
}

function genId(prefix) {
  return `${prefix}_${crypto.randomBytes(12).toString("hex")}`;
}

function safeArray(v) {
  return Array.isArray(v) ? v : [];
}

function mapRole(role) {
  if (role === "developer") return "system";
  return role;
}

async function readRawBody(req) {
  const chunks = [];
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  return Buffer.concat(chunks);
}

function decodeBodyBuffer(buf, encoding) {
  const enc = String(encoding || "identity").toLowerCase();

  if (enc === "identity" || enc === "") return buf;
  if (enc === "gzip") return gunzipSync(buf);
  if (enc === "deflate") return inflateSync(buf);
  if (enc === "br") return brotliDecompressSync(buf);
  if (enc === "zstd") return Buffer.from(zstdDecompress(new Uint8Array(buf)));

  const err = new Error(`unsupported content encoding "${enc}"`);
  err.statusCode = 415;
  throw err;
}

async function readJsonBody(req) {
  if (req.method === "GET" || req.method === "HEAD") return {};

  const rawCompressed = await readRawBody(req);
  const raw = decodeBodyBuffer(rawCompressed, req.headers["content-encoding"]);
  const text = raw.toString("utf8").trim();

  if (!text) return {};

  try {
    return JSON.parse(text);
  } catch (err) {
    const e = new Error(`invalid JSON body: ${err instanceof Error ? err.message : String(err)}`);
    e.statusCode = 400;
    throw e;
  }
}

function extractTextFromContent(content) {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";

  return content
    .map((part) => {
      if (!part || typeof part !== "object") return "";

      if (
        part.type === "input_text" ||
        part.type === "text" ||
        part.type === "output_text"
      ) {
        return part.text || "";
      }

      if (part.type === "input_image") {
        const url = part.image_url || part.url || "";
        return url ? `[image: ${url}]` : "";
      }

      return "";
    })
    .filter(Boolean)
    .join("\n");
}

function normalizeInputToMessages(input) {
  if (typeof input === "string") {
    return [{ role: "user", content: input }];
  }

  if (!Array.isArray(input)) return [];

  const messages = [];

  for (const item of input) {
    if (!item || typeof item !== "object") continue;

    if (item.type === "message") {
      const role = mapRole(item.role || "user");
      const content = extractTextFromContent(item.content);
      messages.push({ role, content });
      continue;
    }

    if (item.type === "function_call_output") {
      messages.push({
        role: "tool",
        tool_call_id: item.call_id || item.id || genId("call"),
        content:
          typeof item.output === "string"
            ? item.output
            : JSON.stringify(item.output ?? ""),
      });
      continue;
    }

    if (item.role) {
      messages.push({
        role: mapRole(item.role),
        content: extractTextFromContent(
          item.content ?? item.input ?? item.text ?? ""
        ),
      });
    }
  }

  return messages;
}

function mapReasoningEffortToThinking(reqBody) {
  const effort =
    reqBody.reasoning?.effort ||
    reqBody.reasoning_effort ||
    reqBody.model_reasoning_effort;

  if (!effort) return undefined;
  if (effort === "high" || effort === "medium") return { type: "enabled" };
  if (effort === "low") return { type: "disabled" };
  return undefined;
}

function mapTools(tools) {
  const deepseekTools = [];

  for (const tool of safeArray(tools)) {
    if (tool?.type === "function") {
      deepseekTools.push({
        type: "function",
        function: {
          name: tool.name,
          description: tool.description || "",
          parameters: tool.parameters || { type: "object", properties: {} },
        },
      });
    }
  }

  return deepseekTools.length ? deepseekTools : undefined;
}

function buildDeepSeekRequest(reqBody) {
  const baseHistory =
    reqBody.previous_response_id && responseStore.has(reqBody.previous_response_id)
      ? structuredClone(responseStore.get(reqBody.previous_response_id).messages)
      : [];

  const messages = [...baseHistory];

  if (reqBody.instructions) {
    messages.push({
      role: "system",
      content: String(reqBody.instructions),
    });
  }

  messages.push(...normalizeInputToMessages(reqBody.input));

  const deepseekReq = {
    model: reqBody.model || "deepseek-chat",
    messages,
    stream: !!reqBody.stream,
  };

  if (typeof reqBody.temperature === "number") {
    deepseekReq.temperature = reqBody.temperature;
  }

  if (typeof reqBody.top_p === "number") {
    deepseekReq.top_p = reqBody.top_p;
  }

  if (typeof reqBody.max_output_tokens === "number") {
    deepseekReq.max_tokens = reqBody.max_output_tokens;
  }

  const thinking = mapReasoningEffortToThinking(reqBody);
  if (thinking) {
    deepseekReq.thinking = thinking;
  }

  const tools = mapTools(reqBody.tools);
  if (tools) {
    deepseekReq.tools = tools;

    if (reqBody.tool_choice) {
      if (typeof reqBody.tool_choice === "string") {
        deepseekReq.tool_choice = reqBody.tool_choice;
      } else if (
        reqBody.tool_choice?.type === "function" &&
        reqBody.tool_choice?.name
      ) {
        deepseekReq.tool_choice = {
          type: "function",
          function: {
            name: reqBody.tool_choice.name,
          },
        };
      }
    }
  }

  if (
    reqBody.text?.format?.type === "json_schema" ||
    reqBody.text?.format?.type === "json_object"
  ) {
    deepseekReq.response_format = { type: "json_object" };
  }

  return { deepseekReq, messages };
}

function buildResponseObject({
  responseId,
  requestBody,
  assistantText,
  deepseekJson,
  toolCalls = [],
}) {
  const output = [];

  if (toolCalls.length) {
    for (const tc of toolCalls) {
      output.push({
        type: "function_call",
        id: genId("fc"),
        call_id: tc.id,
        name: tc.function?.name || "unknown_function",
        arguments: tc.function?.arguments || "{}",
        status: "completed",
      });
    }
  } else {
    output.push({
      id: genId("msg"),
      type: "message",
      status: "completed",
      role: "assistant",
      content: [
        {
          type: "output_text",
          text: assistantText,
          annotations: [],
        },
      ],
    });
  }

  const usage = deepseekJson?.usage
    ? {
        input_tokens: deepseekJson.usage.prompt_tokens ?? 0,
        output_tokens: deepseekJson.usage.completion_tokens ?? 0,
        output_tokens_details: {
          reasoning_tokens:
            deepseekJson.usage.completion_tokens_details?.reasoning_tokens ?? 0,
        },
        total_tokens: deepseekJson.usage.total_tokens ?? 0,
      }
    : null;

  return {
    id: responseId,
    object: "response",
    created_at: nowSec(),
    status: "completed",
    error: null,
    incomplete_details: null,
    instructions: requestBody.instructions ?? null,
    max_output_tokens: requestBody.max_output_tokens ?? null,
    model: deepseekJson?.model || requestBody.model || "deepseek-chat",
    output,
    parallel_tool_calls: true,
    previous_response_id: requestBody.previous_response_id ?? null,
    reasoning: {
      effort: requestBody.reasoning?.effort ?? null,
      summary: null,
    },
    store: true,
    temperature: requestBody.temperature ?? 1,
    text: requestBody.text ?? { format: { type: "text" } },
    tool_choice: requestBody.tool_choice ?? "auto",
    tools: requestBody.tools ?? [],
    top_p: requestBody.top_p ?? 1,
    truncation: requestBody.truncation ?? "disabled",
    usage,
    user: requestBody.user ?? null,
    metadata: requestBody.metadata ?? {},
  };
}

function saveConversation(responseId, priorMessages, reqBody, assistantText, toolCalls = []) {
  const nextMessages = [...priorMessages, ...normalizeInputToMessages(reqBody.input)];

  if (toolCalls.length) {
    nextMessages.push({
      role: "assistant",
      content: "",
      tool_calls: toolCalls,
    });
  } else {
    nextMessages.push({
      role: "assistant",
      content: assistantText,
    });
  }

  responseStore.set(responseId, {
    messages: nextMessages,
    createdAt: Date.now(),
  });
}

setInterval(() => {
  const cutoff = Date.now() - 1000 * 60 * 60 * 6;
  for (const [key, value] of responseStore.entries()) {
    if (value.createdAt < cutoff) {
      responseStore.delete(key);
    }
  }
}, 1000 * 60 * 30);

app.use((req, _res, next) => {
  console.log("---- incoming request ----");
  console.log(req.method, req.url);
  console.log("content-type:", req.headers["content-type"]);
  console.log("content-encoding:", req.headers["content-encoding"]);
  next();
});

app.get("/health", (_req, res) => {
  res.json({ ok: true });
});

app.get("/v1/models", (_req, res) => {
  res.json({
    object: "list",
    data: [
      {
        id: "deepseek-chat",
        object: "model",
        created: 0,
        owned_by: "deepseek",
      },
      {
        id: "deepseek-reasoner",
        object: "model",
        created: 0,
        owned_by: "deepseek",
      },
    ],
  });
});

app.get("/v1/responses", (_req, res) => {
  res.status(405).json({
    error: {
      type: "invalid_method",
      message: "Use POST /v1/responses",
    },
  });
});

app.post(["/v1/responses", "/responses"], async (req, res) => {
  try {
    let requestBody = {};

    try {
      requestBody = await readJsonBody(req);
    } catch (err) {
      const status = err.statusCode || 400;
      return res.status(status).json({
        error: {
          type: status === 415 ? "unsupported_media_type" : "invalid_request",
          message: err instanceof Error ? err.message : String(err),
        },
      });
    }

    const responseId = genId("resp");
    const { deepseekReq, messages: historyMessages } = buildDeepSeekRequest(requestBody);

    const upstream = await fetch(`${DEEPSEEK_BASE_URL}/chat/completions`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${DEEPSEEK_API_KEY}`,
      },
      body: JSON.stringify(deepseekReq),
    });

    if (!upstream.ok) {
      const errText = await upstream.text();
      return res.status(upstream.status).json({
        error: {
          type: "upstream_error",
          message: errText,
        },
      });
    }

    if (requestBody.stream) {
      res.setHeader("Content-Type", "text/event-stream; charset=utf-8");
      res.setHeader("Cache-Control", "no-cache, no-transform");
      res.setHeader("Connection", "keep-alive");

      const msgId = genId("msg");
      let fullText = "";
      let finalModel = requestBody.model || "deepseek-chat";
      let pendingToolCalls = [];
      let streamClosed = false;

      const sendEvent = (event, data) => {
        if (streamClosed) return;
        res.write(`event: ${event}\n`);
        res.write(`data: ${JSON.stringify(data)}\n\n`);
      };

      const initialResponse = {
        id: responseId,
        object: "response",
        created_at: nowSec(),
        status: "in_progress",
        error: null,
        incomplete_details: null,
        instructions: requestBody.instructions ?? null,
        max_output_tokens: requestBody.max_output_tokens ?? null,
        model: requestBody.model || "deepseek-chat",
        output: [],
        parallel_tool_calls: true,
        previous_response_id: requestBody.previous_response_id ?? null,
        reasoning: {
          effort: requestBody.reasoning?.effort ?? null,
          summary: null,
        },
        store: true,
        temperature: requestBody.temperature ?? 1,
        text: requestBody.text ?? { format: { type: "text" } },
        tool_choice: requestBody.tool_choice ?? "auto",
        tools: requestBody.tools ?? [],
        top_p: requestBody.top_p ?? 1,
        truncation: requestBody.truncation ?? "disabled",
        usage: null,
        user: requestBody.user ?? null,
        metadata: requestBody.metadata ?? {},
      };

      sendEvent("response.in_progress", {
        type: "response.in_progress",
        response: initialResponse,
      });

      sendEvent("response.output_item.added", {
        type: "response.output_item.added",
        output_index: 0,
        item: {
          id: msgId,
          type: "message",
          status: "in_progress",
          role: "assistant",
          content: [],
        },
      });

      sendEvent("response.content_part.added", {
        type: "response.content_part.added",
        item_id: msgId,
        output_index: 0,
        content_index: 0,
        part: {
          type: "output_text",
          text: "",
          annotations: [],
        },
      });

      const decoder = new TextDecoder();
      let buffer = "";

      for await (const chunk of upstream.body) {
        buffer += decoder.decode(chunk, { stream: true });

        while (true) {
          const boundary = buffer.indexOf("\n\n");
          if (boundary === -1) break;

          const rawEvent = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);

          const line = rawEvent
            .split("\n")
            .find((l) => l.startsWith("data: "));

          if (!line) continue;

          const payload = line.slice(6).trim();
          if (payload === "[DONE]") continue;

          let json;
          try {
            json = JSON.parse(payload);
          } catch {
            continue;
          }

          finalModel = json.model || finalModel;
          const choice = json.choices?.[0];
          const delta = choice?.delta || {};

          if (typeof delta.content === "string" && delta.content.length) {
            fullText += delta.content;
            sendEvent("response.output_text.delta", {
              type: "response.output_text.delta",
              item_id: msgId,
              output_index: 0,
              content_index: 0,
              delta: delta.content,
            });
          }

          if (Array.isArray(delta.tool_calls) && delta.tool_calls.length) {
            pendingToolCalls = delta.tool_calls;
          }
        }
      }

      const responseObject = buildResponseObject({
        responseId,
        requestBody,
        assistantText: fullText,
        deepseekJson: { model: finalModel },
        toolCalls: pendingToolCalls,
      });

      sendEvent("response.output_text.done", {
        type: "response.output_text.done",
        item_id: msgId,
        output_index: 0,
        content_index: 0,
        text: fullText,
      });

      sendEvent("response.content_part.done", {
        type: "response.content_part.done",
        item_id: msgId,
        output_index: 0,
        content_index: 0,
        part: {
          type: "output_text",
          text: fullText,
          annotations: [],
        },
      });

      sendEvent("response.output_item.done", {
        type: "response.output_item.done",
        output_index: 0,
        item: {
          id: msgId,
          type: "message",
          status: "completed",
          role: "assistant",
          content: [
            {
              type: "output_text",
              text: fullText,
              annotations: [],
            },
          ],
        },
      });

      sendEvent("response.completed", {
        type: "response.completed",
        response: responseObject,
      });

      saveConversation(
        responseId,
        historyMessages,
        requestBody,
        fullText,
        pendingToolCalls
      );

      streamClosed = true;
      res.end();
      return;
    }

    const deepseekJson = await upstream.json();
    const choice = deepseekJson?.choices?.[0] || {};
    const message = choice?.message || {};
    const assistantText = message?.content || "";
    const toolCalls = Array.isArray(message?.tool_calls) ? message.tool_calls : [];

    const responseObject = buildResponseObject({
      responseId,
      requestBody,
      assistantText,
      deepseekJson,
      toolCalls,
    });

    saveConversation(
      responseId,
      historyMessages,
      requestBody,
      assistantText,
      toolCalls
    );

    return res.json(responseObject);
  } catch (err) {
    return res.status(500).json({
      error: {
        type: "proxy_error",
        message: err instanceof Error ? err.message : String(err),
      },
    });
  }
});

app.listen(PORT, () => {
  console.log(`DeepSeek Responses proxy listening on http://127.0.0.1:${PORT}`);
});