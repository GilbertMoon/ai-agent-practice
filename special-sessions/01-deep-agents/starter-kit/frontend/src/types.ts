export type RunStatus = "QUEUED" | "RUNNING" | "WAITING_APPROVAL" | "COMPLETED" | "FAILED";
export type Decision = "SILENT" | "ACTION" | "HOLD";
export type ApprovalStatus = "PENDING_APPROVAL" | "APPROVED" | "REJECTED" | "EXECUTED" | "FAILED" | "SUPERSEDED" | "EXPIRED";

export interface Profile {
  user_id: string;
  display_name: string;
  industry: string | null;
}

export interface Assessment {
  assessment_id: string;
  issue_key: string;
  title: string;
  status: string;
  /** DB jsonb: { hazards, controls, gaps_known, last_reviewed, resolution … } (문자열이 아니다) */
  body: Record<string, unknown> | string | null;
  updated_at: string;
}

export interface Me {
  profile: Record<string, unknown> & { display_name?: string; industry?: string; role?: string; auto_process?: boolean };
  assessments: Assessment[];
}

export interface CatalogItem {
  file: string;
  event_id: string;
  version: number;
  title: string;
  event_type: string;
  industry: string | null;
  status: string | null;
}

export interface RunSummary {
  run_id: string;
  event_id: string;
  event_version: number;
  status: RunStatus;
  path: "deterministic" | "agent";
  decision: Decision | null;
  reason_code: string | null;
  created_at: string;
  finished_at: string | null;
  title: string | null;
  approval_status: ApprovalStatus | null;
  agent_mode?: "live" | "fixture" | null;
}

export interface Todo {
  content: string;
  status: "pending" | "in_progress" | "completed";
}

export interface Approval {
  approval_id: string;
  run_id?: string;
  event_id?: string;
  event_version?: number;
  action_name: string;
  action_args: { channel?: string; subject?: string; message?: string };
  status: ApprovalStatus;
  comment: string | null;
  created_at: string;
  decided_at: string | null;
  executed_at: string | null;
  /** 승인 요청 유효시간 확장 필드(없을 수 있음) */
  expires_at?: string | null;
  closed_reason?: string | null;
  superseded_by_version?: number | null;
  request_ref?: string;
  notification_status?: string | null;
  notification_mode?: string | null;
}

export interface ApprovalValidity {
  ok: boolean;
  code: string;
  reason?: string;
  message: string;
  new_version?: number;
}

export interface ApprovalDetail {
  approval: Approval & { request_ref: string };
  validity: ApprovalValidity;
  run: { run_id: string; status: RunStatus; decision: Decision | null; reason_code: string | null;
         decision_json: RunDetail["decision_json"]; created_at: string; finished_at: string | null } | null;
  event: { event_id?: string; version?: number; title?: string; industry?: string; work_type?: string;
           hazard_types?: string[]; summary?: string; status?: string; synthetic?: boolean };
  latest_event_version: number | null;
  report: { markdown: string; validation: { status: string; problems?: string[] } | null } | null;
  notification: { request_ref: string; mode: string; status: string; attempts: number; last_error: string | null;
                  created_at: string; sent_at: string | null } | null;
  approver_pin_required: boolean;
}

export interface RunDetail {
  run_id: string;
  event_id: string;
  event_version: number;
  status: RunStatus;
  path: string;
  decision: Decision | null;
  reason_code: string | null;
  decision_json: {
    decision?: Decision;
    reason_code?: string;
    reason_summary?: string;
    evidence_ids?: string[];
    requires_approval?: boolean;
    proposal?: Record<string, unknown>;
    report_validation?: { status: string; problems?: string[] };
  } | null;
  todos: Todo[] | null;
  gate: Record<string, unknown> | null;
  usage: Record<string, unknown> | null;
  error: { type?: string; message?: string; code?: string } | null;
  trace: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  event: Record<string, unknown> | null;
  approval: Approval | null;
  has_report: boolean;
}

export interface RunEvent {
  seq: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface EvidenceRow {
  chunk_id: string;
  rank: number;
  score: number;
  query: string;
  document_id: string;
  page: number;
  text: string;
  title: string;
  publisher: string | null;
  category: string | null;
  source_url: string | null;
  cited: boolean;
}

export interface WorkspaceFile {
  name: string;
  bytes: number;
}

export interface Report {
  markdown: string;
  validation: { status: string; problems?: string[] } | null;
  updated_at: string;
}

export interface OutboxItem {
  outbox_id: string;
  approval_id: string;
  run_id: string;
  channel: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface Ready {
  status: string;
  database: Record<string, unknown>;
  agent_mode?: "live" | "fixture";
  llm_configured: boolean;
  chat_model: string | null;
  embedding_model: string | null;
  langsmith_tracing: boolean;
  langsmith_project: string | null;
  notify_mode?: string;
  approval_ttl_minutes?: number;
  approver_pin_required?: boolean;
}

export interface SubmitResult {
  run_id: string;
  created: boolean;
  path: string;
  decision?: Decision;
  reason_code?: string;
  /** 새 실행이 없을 때(path="existing") 기존 실행 상태 구분과 서버 안내 문구 */
  status?: RunStatus | null;
  outcome?: string;
  message?: string;
}
