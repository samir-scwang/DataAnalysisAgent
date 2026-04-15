import { apiFetch } from "@/lib/api-client";
import { API_CONFIG, API_URLS, buildApiUrl, buildApiUrlWithParams } from "@/lib/config";

export const LEGACY_WORKSPACE_ID = "legacy-default";
const WORKSPACES_ENDPOINT = "/v1/workspaces";

type WorkspaceMode = "legacy" | "scoped";

export interface WorkspaceSummary {
  workspace_id: string;
  name: string;
  slug: string;
  status: string;
  created_at?: string;
  updated_at?: string;
  legacy?: boolean;
}

export interface WorkspaceSessionSummary {
  id: string;
  workspace_id?: string;
  name: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  last_message_preview?: string;
}

export interface WorkspaceSessionDetailResponse {
  session: WorkspaceSessionSummary;
  messages: Array<Record<string, unknown>>;
}

export interface CommandHistoryEvent {
  event_id: string;
  user_id?: string;
  workspace_id?: string;
  session_id?: string;
  event_type: string;
  command_text: string;
  command_kind: string;
  cwd_relpath?: string;
  interpreter_path?: string;
  status: string;
  exit_code?: number | null;
  stdout_excerpt?: string | null;
  stderr_excerpt?: string | null;
  generated_file_relpath?: string | null;
  started_at?: string;
  finished_at?: string | null;
  metadata_json?: string | null;
}

function toError(status: number) {
  const error = new Error(`HTTP ${status}`) as Error & { status?: number };
  error.status = status;
  return error;
}

function normalizeSlug(value: string) {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "") || "workspace";
}

export function isLegacyWorkspaceId(workspaceId?: string | null) {
  return !workspaceId || workspaceId === LEGACY_WORKSPACE_ID;
}

export function createLegacyWorkspace(): WorkspaceSummary {
  return {
    workspace_id: LEGACY_WORKSPACE_ID,
    name: "Default Workspace",
    slug: "default-workspace",
    status: "active",
    legacy: true,
  };
}

function normalizeWorkspace(raw: Record<string, any>): WorkspaceSummary {
  const name = String(raw.name ?? raw.title ?? raw.slug ?? "Workspace").trim() || "Workspace";
  const workspaceId = String(
    raw.workspace_id ?? raw.id ?? raw.workspaceId ?? raw.slug ?? LEGACY_WORKSPACE_ID
  );

  return {
    workspace_id: workspaceId,
    name,
    slug: String(raw.slug ?? normalizeSlug(name)),
    status: String(raw.status ?? "active"),
    created_at: raw.created_at ?? raw.createdAt,
    updated_at: raw.updated_at ?? raw.updatedAt,
    legacy: Boolean(raw.legacy) || workspaceId === LEGACY_WORKSPACE_ID,
  };
}

function normalizeSession(raw: Record<string, any>): WorkspaceSessionSummary {
  const name = String(raw.name ?? raw.title ?? "New Session").trim() || "New Session";
  return {
    id: String(raw.id ?? raw.session_id ?? raw.sessionId ?? ""),
    workspace_id: raw.workspace_id ?? raw.workspaceId,
    name,
    created_at: String(raw.created_at ?? raw.createdAt ?? ""),
    updated_at: String(raw.updated_at ?? raw.updatedAt ?? ""),
    message_count: Number(raw.message_count ?? raw.messageCount ?? 0),
    last_message_preview: raw.last_message_preview ?? raw.lastMessagePreview,
  };
}

function normalizeCommandEvent(raw: Record<string, any>): CommandHistoryEvent {
  return {
    event_id: String(raw.event_id ?? raw.id ?? crypto.randomUUID()),
    user_id: raw.user_id,
    workspace_id: raw.workspace_id,
    session_id: raw.session_id,
    event_type: String(raw.event_type ?? raw.type ?? "command_finished"),
    command_text: String(raw.command_text ?? raw.command ?? "").trim(),
    command_kind: String(raw.command_kind ?? raw.kind ?? "shell"),
    cwd_relpath: raw.cwd_relpath,
    interpreter_path: raw.interpreter_path,
    status: String(raw.status ?? "completed"),
    exit_code: raw.exit_code ?? null,
    stdout_excerpt: raw.stdout_excerpt ?? null,
    stderr_excerpt: raw.stderr_excerpt ?? null,
    generated_file_relpath: raw.generated_file_relpath ?? null,
    started_at: raw.started_at ?? raw.startedAt,
    finished_at: raw.finished_at ?? raw.finishedAt ?? null,
    metadata_json: raw.metadata_json ?? null,
  };
}

function workspaceEndpoint(path = "") {
  return buildApiUrl(`${WORKSPACES_ENDPOINT}${path}`);
}

function workspaceSessionsUrl(workspaceId: string) {
  return workspaceEndpoint(`/${encodeURIComponent(workspaceId)}/sessions`);
}

function workspaceSessionUrl(workspaceId: string, sessionId: string) {
  return `${workspaceSessionsUrl(workspaceId)}/${encodeURIComponent(sessionId)}`;
}

function workspaceSessionCommandsUrl(workspaceId: string, sessionId: string) {
  return `${workspaceSessionUrl(workspaceId, sessionId)}/commands`;
}

async function readJson(response: Response) {
  if (!response.ok) {
    throw toError(response.status);
  }
  return response.json();
}

async function legacyListSessions() {
  const response = await apiFetch(API_URLS.SESSIONS, { cache: "no-store" });
  const data = await readJson(response);
  return Array.isArray(data?.sessions)
    ? data.sessions.map((item: Record<string, any>) => normalizeSession(item))
    : [];
}

export async function listWorkspaces(): Promise<{
  mode: WorkspaceMode;
  workspaces: WorkspaceSummary[];
}> {
  try {
    const response = await apiFetch(workspaceEndpoint(), { cache: "no-store" });
    if (!response.ok) {
      if ([401, 403, 404].includes(response.status)) {
        return { mode: "legacy", workspaces: [createLegacyWorkspace()] };
      }
      throw toError(response.status);
    }
    const data = await response.json();
    const workspaces = Array.isArray(data?.workspaces)
      ? data.workspaces.map((item: Record<string, any>) => normalizeWorkspace(item))
      : [];
    if (!workspaces.length) {
      return { mode: "scoped", workspaces: [] };
    }
    return { mode: "scoped", workspaces };
  } catch (error) {
    if ((error as { status?: number })?.status && [401, 403, 404].includes((error as { status?: number }).status!)) {
      return { mode: "legacy", workspaces: [createLegacyWorkspace()] };
    }
    throw error;
  }
}

export async function createWorkspace(name: string): Promise<WorkspaceSummary> {
  const response = await apiFetch(workspaceEndpoint(), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  const data = await readJson(response);
  return normalizeWorkspace(data?.workspace ?? data);
}

export async function adoptLegacySession(
  legacySessionId: string,
  workspaceName = ""
): Promise<{ workspace: WorkspaceSummary; session: WorkspaceSessionSummary }> {
  const response = await apiFetch(
    buildApiUrl(`${WORKSPACES_ENDPOINT}/adopt-legacy-session`),
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        legacy_session_id: legacySessionId,
        workspace_name: workspaceName,
      }),
    }
  );
  const data = await readJson(response);
  return {
    workspace: normalizeWorkspace(data?.workspace ?? {}),
    session: normalizeSession(data?.session ?? {}),
  };
}

export async function listSessionsForWorkspace(workspaceId: string): Promise<{
  mode: WorkspaceMode;
  sessions: WorkspaceSessionSummary[];
}> {
  if (isLegacyWorkspaceId(workspaceId)) {
    return { mode: "legacy", sessions: await legacyListSessions() };
  }

  try {
    const response = await apiFetch(workspaceSessionsUrl(workspaceId), {
      cache: "no-store",
    });
    if (!response.ok) {
      if (response.status === 404) {
        return { mode: "legacy", sessions: await legacyListSessions() };
      }
      throw toError(response.status);
    }
    const data = await response.json();
    return {
      mode: "scoped",
      sessions: Array.isArray(data?.sessions)
        ? data.sessions.map((item: Record<string, any>) => normalizeSession(item))
        : [],
    };
  } catch (error) {
    if ((error as { status?: number })?.status === 404) {
      return { mode: "legacy", sessions: await legacyListSessions() };
    }
    throw error;
  }
}

export async function createSessionForWorkspace(workspaceId: string, name = "") {
  if (isLegacyWorkspaceId(workspaceId)) {
    const response = await apiFetch(API_URLS.SESSIONS, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    const data = await readJson(response);
    return {
      mode: "legacy" as const,
      detail: {
        session: normalizeSession(data?.session ?? {}),
        messages: Array.isArray(data?.messages) ? data.messages : [],
      },
    };
  }

  try {
    const response = await apiFetch(workspaceSessionsUrl(workspaceId), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, title: name }),
    });
    if (!response.ok) {
      if (response.status === 404) {
        return createSessionForWorkspace(LEGACY_WORKSPACE_ID, name);
      }
      throw toError(response.status);
    }
    const data = await response.json();
    return {
      mode: "scoped" as const,
      detail: {
        session: normalizeSession(data?.session ?? {}),
        messages: Array.isArray(data?.messages) ? data.messages : [],
      },
    };
  } catch (error) {
    if ((error as { status?: number })?.status === 404) {
      return createSessionForWorkspace(LEGACY_WORKSPACE_ID, name);
    }
    throw error;
  }
}

export async function getSessionDetailForWorkspace(workspaceId: string, sessionId: string) {
  const targetUrl = isLegacyWorkspaceId(workspaceId)
    ? `${API_URLS.SESSIONS}/${encodeURIComponent(sessionId)}`
    : workspaceSessionUrl(workspaceId, sessionId);

  const response = await apiFetch(targetUrl, { cache: "no-store" });
  if (!response.ok) {
    if (response.status === 404 && !isLegacyWorkspaceId(workspaceId)) {
      return getSessionDetailForWorkspace(LEGACY_WORKSPACE_ID, sessionId);
    }
    throw toError(response.status);
  }
  const data = await response.json();
  return {
    session: normalizeSession(data?.session ?? {}),
    messages: Array.isArray(data?.messages) ? data.messages : [],
  } as WorkspaceSessionDetailResponse;
}

export async function renameSessionForWorkspace(workspaceId: string, sessionId: string, name: string) {
  const targetUrl = isLegacyWorkspaceId(workspaceId)
    ? `${API_URLS.SESSIONS}/${encodeURIComponent(sessionId)}`
    : workspaceSessionUrl(workspaceId, sessionId);

  const response = await apiFetch(targetUrl, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, title: name }),
  });
  if (!response.ok) {
    if (response.status === 404 && !isLegacyWorkspaceId(workspaceId)) {
      return renameSessionForWorkspace(LEGACY_WORKSPACE_ID, sessionId, name);
    }
    throw toError(response.status);
  }
  const data = await response.json();
  return normalizeSession(data?.session ?? {});
}

export async function deleteSessionForWorkspace(workspaceId: string, sessionId: string) {
  const targetUrl = isLegacyWorkspaceId(workspaceId)
    ? `${API_URLS.SESSIONS}/${encodeURIComponent(sessionId)}`
    : workspaceSessionUrl(workspaceId, sessionId);

  const response = await apiFetch(targetUrl, { method: "DELETE" });
  if (!response.ok) {
    if (response.status === 404 && !isLegacyWorkspaceId(workspaceId)) {
      return deleteSessionForWorkspace(LEGACY_WORKSPACE_ID, sessionId);
    }
    throw toError(response.status);
  }
  return response.json();
}

export async function saveSessionMessagesForWorkspace(
  workspaceId: string,
  sessionId: string,
  payload: Record<string, unknown>
) {
  const targetUrl = isLegacyWorkspaceId(workspaceId)
    ? `${API_URLS.SESSIONS}/${encodeURIComponent(sessionId)}/messages`
    : `${workspaceSessionUrl(workspaceId, sessionId)}/messages`;

  const response = await apiFetch(targetUrl, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    if (response.status === 404 && !isLegacyWorkspaceId(workspaceId)) {
      return saveSessionMessagesForWorkspace(LEGACY_WORKSPACE_ID, sessionId, payload);
    }
    throw toError(response.status);
  }
  const data = await response.json();
  return {
    session: normalizeSession(data?.session ?? {}),
    messages: Array.isArray(data?.messages) ? data.messages : [],
  } as WorkspaceSessionDetailResponse;
}

export async function listCommandEventsForSession(workspaceId: string, sessionId: string) {
  if (!sessionId || isLegacyWorkspaceId(workspaceId)) {
    return [] as CommandHistoryEvent[];
  }

  const response = await apiFetch(workspaceSessionCommandsUrl(workspaceId, sessionId), {
    cache: "no-store",
  });
  if (!response.ok) {
    if ([401, 403, 404].includes(response.status)) {
      return [];
    }
    throw toError(response.status);
  }
  const data = await response.json();
  const rawEvents = Array.isArray(data?.events)
    ? data.events
    : Array.isArray(data?.commands)
      ? data.commands
      : [];
  return rawEvents.map((item: Record<string, any>) => normalizeCommandEvent(item));
}

export function withWorkspaceScopeParams(
  params: Record<string, string | number | boolean | null | undefined>,
  workspaceId?: string | null,
  sessionId?: string | null
) {
  const next = { ...params };
  if (workspaceId && !isLegacyWorkspaceId(workspaceId)) {
    next.workspace_id = workspaceId;
  }
  if (sessionId) {
    next.session_id = sessionId;
  }
  return next;
}

export function buildScopedWorkspaceUrl(
  endpoint: string,
  params: Record<string, string | number | boolean | null | undefined>,
  workspaceId?: string | null,
  sessionId?: string | null
) {
  return buildApiUrlWithParams(endpoint, withWorkspaceScopeParams(params, workspaceId, sessionId));
}
