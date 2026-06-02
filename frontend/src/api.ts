import type { AgentResult, ChatResponse, HistoryItem } from "./types";

async function parseJson<T>(r: Response): Promise<T> {
  const text = await r.text();
  if (!r.ok) {
    let detail = text;
    try {
      const j = JSON.parse(text);
      detail = j.detail ?? text;
    } catch {
      /* ignore */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return text ? (JSON.parse(text) as T) : ({} as T);
}

export async function getProfile(): Promise<{ company: string; job_title: string }> {
  const r = await fetch("/api/profile");
  return parseJson(r);
}

export async function saveProfile(company: string, job_title: string) {
  const r = await fetch("/api/profile", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ company, job_title }),
  });
  return parseJson<{ company: string; job_title: string }>(r);
}

export async function sendChat(message: string, files: File[]): Promise<ChatResponse> {
  const fd = new FormData();
  fd.append("message", message);
  for (const f of files) fd.append("files", f);
  const r = await fetch("/api/chat", { method: "POST", body: fd });
  return parseJson<ChatResponse>(r);
}

export async function listHistory(): Promise<{ items: HistoryItem[] }> {
  const r = await fetch("/api/history");
  return parseJson(r);
}

export async function getHistoryDetail(id: string): Promise<HistoryItem & { result: AgentResult }> {
  const r = await fetch(`/api/history/${id}`);
  return parseJson(r);
}

export async function searchKb(
  query: string,
  collection: "business" | "personal",
): Promise<{ hits: { id: string; document: string; metadata: Record<string, unknown>; distance: number }[] }> {
  const r = await fetch("/api/knowledge/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, collection, top_k: 5 }),
  });
  return parseJson(r);
}
