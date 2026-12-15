import type {
  Approval, ApprovalDetail, CatalogItem, EvidenceRow, Me, OutboxItem, Profile, Ready, Report, RunDetail, RunEvent, RunSummary,
  SubmitResult, WorkspaceFile,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

const BASE = "/api";

async function request<T>(path: string, user: string | null, init: RequestInit = {}, text = false): Promise<T> {
  const headers = new Headers(init.headers);
  if (user) headers.set("X-User-Id", user);
  if (init.body) headers.set("Content-Type", "application/json");
  const res = await fetch(BASE + path, { ...init, headers });
  if (!res.ok) {
    let code = "HTTP_" + res.status;
    let message = res.statusText || "요청에 실패했습니다.";
    try {
      const body = await res.json();
      if (body?.error) {
        code = body.error.code ?? code;
        message = body.error.message ?? message;
      }
    } catch {
      /* 본문이 JSON이 아님 */
    }
    throw new ApiError(res.status, code, message);
  }
  return (text ? res.text() : res.json()) as Promise<T>;
}

export const api = {
  ready: () => request<Ready>("/ready", null),
  profiles: () => request<Profile[]>("/profiles", null),
  me: (u: string) => request<Me>("/me", u),
  catalog: () => request<CatalogItem[]>("/events/catalog", null),
  replay: (u: string, file: string) =>
    request<SubmitResult>("/events/replay", u, { method: "POST", body: JSON.stringify({ file }) }),
  runs: (u: string) => request<RunSummary[]>("/runs", u),
  run: (u: string, id: string) => request<RunDetail>(`/runs/${encodeURIComponent(id)}`, u),
  runEvents: (u: string, id: string, after = 0) =>
    request<RunEvent[]>(`/runs/${encodeURIComponent(id)}/events?after=${after}`, u),
  evidence: (u: string, id: string) => request<EvidenceRow[]>(`/runs/${encodeURIComponent(id)}/evidence`, u),
  files: (u: string, id: string) => request<WorkspaceFile[]>(`/runs/${encodeURIComponent(id)}/files`, u),
  file: (u: string, id: string, name: string) =>
    request<string>(`/runs/${encodeURIComponent(id)}/files/${encodeURIComponent(name)}`, u, {}, true),
  report: (u: string, id: string) => request<Report>(`/runs/${encodeURIComponent(id)}/report`, u),
  approvals: (u: string, status?: string) =>
    request<Approval[]>("/approvals" + (status ? `?status=${encodeURIComponent(status)}` : ""), u),
  approval: (u: string, approvalId: string) =>
    request<ApprovalDetail>(`/approvals/${encodeURIComponent(approvalId)}`, u),
  lookupApproval: (u: string, ref: string) =>
    request<{ approval_id: string }>(`/approvals/lookup/${encodeURIComponent(ref.trim().toUpperCase())}`, u),
  approve: (u: string, approvalId: string, comment?: string, pin?: string) =>
    request<{ status: string }>(`/approvals/${encodeURIComponent(approvalId)}/approve`, u,
      { method: "POST", body: JSON.stringify({ comment: comment || null }), headers: pin ? { "X-Approver-Pin": pin } : {} }),
  reject: (u: string, approvalId: string, comment?: string, pin?: string) =>
    request<{ status: string }>(`/approvals/${encodeURIComponent(approvalId)}/reject`, u,
      { method: "POST", body: JSON.stringify({ comment: comment || null }), headers: pin ? { "X-Approver-Pin": pin } : {} }),
  outbox: (u: string) => request<OutboxItem[]>("/outbox", u),
};

export const streamUrl = (u: string, id: string, after = 0) =>
  `${BASE}/runs/${encodeURIComponent(id)}/stream?user=${encodeURIComponent(u)}&after=${after}`;

export const downloadUrl = (u: string, id: string) =>
  `${BASE}/runs/${encodeURIComponent(id)}/report/download?user=${encodeURIComponent(u)}`;

export const OFFLINE_TEXT = "서버에 연결할 수 없습니다. 백엔드가 실행 중인지 확인하세요.";

/** 개발 서버 프록시(Vite)가 백엔드에 닿지 못하면 JSON 오류 본문 없이 502·503·504를 돌려준다(#325). */
export const isGatewayError = (e: ApiError) => [502, 503, 504].includes(e.status) && e.code === `HTTP_${e.status}`;

export const errorText = (e: unknown) => {
  if (!(e instanceof ApiError)) return OFFLINE_TEXT;
  if (isGatewayError(e)) return `${OFFLINE_TEXT} (${e.code})`;
  return `${e.message} (${e.code})`;
};
