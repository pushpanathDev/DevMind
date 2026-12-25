/**
 * API client for the DevMind FastAPI backend.
 *
 * Regular REST calls go through the Next.js /api/* rewrite proxy.
 * SSE streaming endpoints bypass the proxy and connect directly to
 * the backend — the Next.js rewrite proxy has an internal timeout
 * (~120 s) that kills long-running SSE connections before the answer
 * completes.
 */

import type {
  CityFile,
  ConversationMode,
  ConversationOut,
  ConversationWithMessages,
  FilmData,
  MainPart,
  QueryStreamEvent,
  Repo,
  RepoFile,
  User,
} from "./types";
import { clearToken, getToken } from "./auth";

const BASE = "/api";
const STREAM_BASE =
  process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** The reason the server gives, or the status when there is none. */
async function readError(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => null);
  return new ApiError(res.status, body?.detail ?? `HTTP ${res.status}`);
}

/** Sends the login token along. When the login has expired, the login page opens. */
async function fetchWithAuth(url: string, init: RequestInit): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(url, { ...init, headers });
  if (res.status === 401) {
    clearToken();
    const page = window.location.pathname;
    if (page !== "/login" && page !== "/auth/callback") window.location.href = "/login";
  }
  return res;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetchWithAuth(`${BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json" },
  });

  if (res.status === 401) return undefined as T;

  if (!res.ok) throw await readError(res);

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

function parseSSEDataLine(line: string): unknown {
  if (!line.startsWith("data: ")) return undefined;
  try {
    return JSON.parse(line.slice(6));
  } catch {
    return undefined;
  }
}

/** Yield each parsed `data:` payload from an SSE response; malformed lines are skipped. */
async function* readSSEStream(response: Response): AsyncGenerator<unknown> {
  if (!response.body) throw new Error("SSE response has no body");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        const evt = parseSSEDataLine(line);
        if (evt !== undefined) yield evt;
      }
    }
    buffer += decoder.decode();
    for (const line of buffer.split(/\r?\n/)) {
      const evt = parseSSEDataLine(line);
      if (evt !== undefined) yield evt;
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}

// ---------- Auth ----------

export const fetchCurrentUser = () => request<User>("/auth/me");

// ---------- Repos ----------

export const listRepos = () => request<Repo[]>("/repos");

export const getRepo = (id: string) => request<Repo>(`/repos/${id}`);

export const listFiles = (id: string) => request<RepoFile[]>(`/repos/${id}/files`);

/** The functions that hold the repo together, best first. Empty without calls between files. */
export const listMainParts = (id: string) => request<MainPart[]>(`/repos/${id}/main-parts`);

/** The files of a repo as buildings. */
export const getCity = (id: string) => request<{ files: CityFile[] }>(`/repos/${id}/city`);

/** The data for the film of a repo being added, as far as it is known. */
export const getRepoFilm = (id: string, signal: AbortSignal) =>
  request<FilmData>(`/repos/${id}/film`, { signal });

/** Read authenticated repo indexing status events from the SSE endpoint. */
export async function streamRepoStatus(
  repoId: string,
  onEvent: (event: Record<string, unknown>) => void,
  signal: AbortSignal,
): Promise<void> {
  const res = await fetchWithAuth(`${STREAM_BASE}/repos/${repoId}/stream`, {
    method: "GET",
    headers: { Accept: "text/event-stream" },
    signal,
  });

  if (!res.ok) throw await readError(res);

  for await (const evt of readSSEStream(res)) {
    onEvent(evt as Record<string, unknown>);
  }
}

export const createRepo = (gitUrl: string) =>
  request<Repo>("/repos", {
    method: "POST",
    body: JSON.stringify({ git_url: gitUrl }),
  });

export const deleteRepo = (id: string) =>
  request<void>(`/repos/${id}`, { method: "DELETE" });

export const reindexRepo = (id: string) =>
  request<Repo>(`/repos/${id}/reindex`, { method: "POST" });

// ---------- Conversations ----------

export async function createConversation(
  repoId: string,
  title: string,
  mode: ConversationMode,
): Promise<ConversationOut> {
  return request<ConversationOut>(`/repos/${repoId}/conversations`, {
    method: "POST",
    body: JSON.stringify({ title, mode }),
  });
}

export async function listConversations(repoId: string): Promise<ConversationOut[]> {
  return request<ConversationOut[]>(`/repos/${repoId}/conversations`);
}

export async function getConversation(repoId: string, convId: string): Promise<ConversationWithMessages> {
  return request<ConversationWithMessages>(`/repos/${repoId}/conversations/${convId}`);
}

export async function renameConversation(
  repoId: string,
  convId: string,
  title: string,
): Promise<ConversationOut> {
  return request<ConversationOut>(`/repos/${repoId}/conversations/${convId}/title`, {
    method: "PATCH",
    body: JSON.stringify({ title }),
  });
}

export async function deleteConversation(repoId: string, convId: string): Promise<void> {
  await request<void>(`/repos/${repoId}/conversations/${convId}`, { method: "DELETE" });
}

// ---------- Questions ----------

/**
 * Asks a question and reads the answer event by event. Without a conversation nothing is saved.
 * retry: the question is asked again and is not saved twice.
 *
 * Events arrive in this order: status (while waiting), agent_step and agent_done (agent only),
 * meta, token, replace, meta_update, done; or error / rate_limit, then done.
 *
 * Uses fetch and not EventSource, because EventSource cannot send a POST.
 */
export async function streamAnswer(
  repoId: string,
  conversationId: string | null,
  question: string,
  mode: ConversationMode,
  retry: boolean,
  onEvent: (evt: QueryStreamEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  let path = `/repos/${repoId}/query/stream`;
  if (conversationId) path = `/repos/${repoId}/conversations/${conversationId}/query/stream`;
  const res = await fetchWithAuth(`${STREAM_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, mode, retry }),
    signal,
  });

  if (res.status === 401) return;
  if (!res.ok) throw await readError(res);

  for await (const raw of readSSEStream(res)) {
    const evt = raw as QueryStreamEvent;
    onEvent(evt);
    if (evt.type === "done") return;
  }
}
