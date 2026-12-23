import type {
  CheckResult,
  ConversationDetail,
  ConversationSummary,
  EvalSummary,
  ModelListResult,
  ModelConfigItem,
  Preset,
  TraceEvent
} from "./types";

async function parseError(response: Response): Promise<string> {
  try {
    const data = await response.json();
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.errors) && data.errors[0]?.msg) return data.errors[0].msg;
  } catch {
    /* ignore */
  }
  return `请求失败（HTTP ${response.status}）`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init
  });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as T;
}

export const api = {
  presets: () => request<{ presets: Preset[]; demo_today: string }>("/api/presets"),
  configs: () => request<{ configs: ModelConfigItem[] }>("/api/configs"),
  createConfig: (payload: Record<string, unknown>) =>
    request<{ config: ModelConfigItem }>("/api/configs", {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  updateConfig: (id: string, payload: Record<string, unknown>) =>
    request<{ config: ModelConfigItem }>(`/api/configs/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload)
    }),
  deleteConfig: (id: string) =>
    request<{ ok: boolean }>(`/api/configs/${id}`, { method: "DELETE" }),
  testConnection: (payload: Record<string, unknown>) =>
    request<CheckResult>("/api/configs/test-connection", {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  testTools: (payload: Record<string, unknown>) =>
    request<CheckResult>("/api/configs/test-tools", {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  models: (payload: Record<string, unknown>) =>
    request<ModelListResult>("/api/configs/models", {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  conversations: () =>
    request<{ conversations: ConversationSummary[] }>("/api/conversations"),
  createConversation: () =>
    request<{ conversation: ConversationDetail }>("/api/conversations", { method: "POST" }),
  conversation: (id: string) =>
    request<{ conversation: ConversationDetail }>(`/api/conversations/${id}`),
  deleteConversation: (id: string) =>
    request<{ ok: boolean }>(`/api/conversations/${id}`, { method: "DELETE" }),
  traces: () =>
    request<{
      traces: Array<{
        trace_id: string;
        title: string;
        event_count: number;
        last_type: string;
        elapsed_ms: number;
      }>;
    }>("/api/traces"),
  trace: (id: string) =>
    request<{ trace_id: string; events: TraceEvent[] }>(`/api/traces/${id}`),
  evaluationSummaries: () => request<{ runs: EvalSummary[] }>("/api/evaluation/summaries")
};

export interface StreamHandlers {
  onTrace: (event: TraceEvent) => void;
  onEnd: (data: any) => void;
  onError: (data: any) => void;
}

export async function streamMessage(
  conversationId: string,
  payload: { message: string; config_id: string },
  handlers: StreamHandlers
): Promise<void> {
  const response = await fetch(`/api/conversations/${conversationId}/messages`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  if (!response.ok || !response.body) throw new Error(await parseError(response));
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  const dispatch = (frame: string) => {
    let eventName = "message";
    const dataLines: string[] = [];
    for (const rawLine of frame.split("\n")) {
      const line = rawLine.replace(/\r$/, "");
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) return;
    const parsed = JSON.parse(dataLines.join("\n"));
    if (eventName === "trace") handlers.onTrace(parsed as TraceEvent);
    else if (eventName === "end") handlers.onEnd(parsed);
    else if (eventName === "error") handlers.onError(parsed);
  };
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      if (frame.trim()) dispatch(frame);
      boundary = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) dispatch(buffer);
}
