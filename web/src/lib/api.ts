import type { AuditEntry, RunResponse, StreamStep, StreamResult, UploadResponse } from "./types";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8888";
const WS_BASE = API_BASE.replace(/^http/, "ws");

export async function runAgent(prompt: string): Promise<RunResponse> {
  const res = await fetch(`${API_BASE}/agent/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(err.detail ?? "Request failed");
  }
  return res.json();
}

export async function uploadFile(file: File): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const res = await fetch(`${API_BASE}/ingest/data`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Upload failed" }));
    throw new Error(err.detail ?? "Upload failed");
  }
  return res.json();
}

export interface AISuggestion {
  label: string;
  prompt: string;
}

export async function getAISuggestions(): Promise<AISuggestion[]> {
  try {
    const res = await fetch(`${API_BASE}/agent/suggestions`);
    if (!res.ok) return [];
    const data = await res.json();
    return data.suggestions ?? [];
  } catch {
    return [];
  }
}

export async function proposeCellEdit(
  row: number,
  column: string,
  value: string | number,
): Promise<{ diff: { type: "update_cells"; changes: import("./types").CellChange[] } }> {
  const res = await fetch(`${API_BASE}/cells/edit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ row, column, value }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Edit failed" }));
    throw new Error(err.detail ?? "Edit failed");
  }
  return res.json();
}

export async function applyDiff(diff: import("./types").Diff): Promise<{ transactions: import("./types").Transaction[] }> {
  const res = await fetch(`${API_BASE}/agent/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ diff }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Apply failed" }));
    throw new Error(err.detail ?? "Apply failed");
  }
  return res.json();
}

export async function getAuditLog(): Promise<AuditEntry[]> {
  const res = await fetch(`${API_BASE}/audit/log`);
  if (!res.ok) throw new Error("Failed to fetch audit log");
  return res.json();
}

export interface ProviderInfo {
  id: string;
  name: string;
  free: boolean;
  configured: boolean;
  healthy: boolean;
}

export interface ProvidersResponse {
  default: string;
  available: ProviderInfo[];
}

export async function getProviders(): Promise<ProvidersResponse> {
  const res = await fetch(`${API_BASE}/providers`);
  if (!res.ok) throw new Error("Failed to fetch providers");
  return res.json();
}

export interface AskResponse {
  message: string;
  mode: string;
}

export function streamAgent(
  prompt: string,
  onStep: (step: StreamStep) => void,
  onResult: (result: StreamResult) => void,
  onError: (message: string) => void,
): () => void {
  const ws = new WebSocket(`${WS_BASE}/agent/ws`);

  ws.onopen = () => {
    ws.send(JSON.stringify({ prompt }));
  };

  ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    if (data.type === "result") {
      onResult(data as StreamResult);
    } else if (data.type === "error") {
      onError(data.message);
    } else if (data.type !== "session") {
      onStep(data as StreamStep);
    }
  };

  ws.onerror = () => onError("WebSocket connection failed");
  ws.onclose = () => {};

  return () => ws.close();
}

export async function askAgent(prompt: string, mode: "ask" | "plan"): Promise<AskResponse> {
  const res = await fetch(`${API_BASE}/agent/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, mode }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "Request failed" }));
    throw new Error(err.detail ?? "Request failed");
  }
  return res.json();
}
