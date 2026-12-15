// 화면 표시용 한국어 레이블. 백엔드 코드값은 그대로 두고 표시만 바꾼다.
export const DECISION_LABEL: Record<string, string> = {
  SILENT: "알림 없음(SILENT)",
  ACTION: "조치 필요(ACTION)",
  HOLD: "보류(HOLD)",
};

export const STATUS_LABEL: Record<string, string> = {
  QUEUED: "대기열",
  RUNNING: "실행 중",
  WAITING_APPROVAL: "승인 대기",
  COMPLETED: "완료",
  FAILED: "실패",
};

export const APPROVAL_LABEL: Record<string, string> = {
  PENDING_APPROVAL: "승인 대기",
  APPROVED: "승인됨",
  REJECTED: "거절됨",
  EXECUTED: "실행됨(Mock 발송)",
  FAILED: "실행 실패",
  SUPERSEDED: "새 버전으로 대체됨",
  EXPIRED: "유효시간 만료",
};

export const REASON_LABEL: Record<string, string> = {
  RELEVANT_NEW_RISK: "사용자와 관련된 새 위험",
  ASSESSMENT_GAP: "기존 평가에 공백",
  MATERIAL_CORRECTION: "이벤트 내용의 실질적 정정",
  NOT_RELEVANT: "사용자와 관련 없음",
  DUPLICATE_EVENT: "같은 내용의 이벤트가 이미 처리됨",
  NON_MATERIAL_CHANGE: "실질적 변경 없음",
  ALREADY_RESOLVED: "이미 해결된 이슈",
  STALE_VERSION: "이전 버전 이벤트",
  ALREADY_COVERED: "기존 평가에 이미 반영됨",
  INSUFFICIENT_EVIDENCE: "근거 부족",
  INSUFFICIENT_INFORMATION: "이벤트 정보 부족",
  CONFLICTING_EVIDENCE: "근거 상충",
  NO_EVIDENCE: "근거 문서 없음",
  CITATION_INVALID: "인용 검증 실패",
  AGENT_INCOMPLETE: "에이전트가 판단을 제출하지 않음",
  LAW_REFERENCE_UNVERIFIED: "법령 조항이 근거에서 확인되지 않음",
};

export const EVENT_LABEL: Record<string, string> = {
  run_queued: "실행 대기열 등록",
  run_started: "실행 시작",
  plan_updated: "계획(Todo) 갱신",
  subagent_started: "Subagent 시작",
  subagent_completed: "Subagent 완료",
  tool_started: "도구 호출",
  tool_completed: "도구 완료",
  tool_blocked: "도구 차단",
  evidence_retrieved: "근거 검색",
  file_created: "파일 생성",
  file_updated: "파일 수정",
  report_saved: "보고서 저장",
  decision_made: "판단 확정",
  server_nudge: "서버 재요청",
  approval_required: "승인 요청",
  notification: "승인 대기 알림",
  approval_decided: "승인 결정",
  run_resumed: "실행 재개",
  approval_result: "승인 실행 결과",
  run_completed: "실행 완료",
  run_failed: "실행 실패",
};

export const SUBAGENT_LABEL: Record<string, string> = {
  "research-analyst": "자료 조사 (research-analyst)",
  "safety-analyst": "위험 분석 (safety-analyst)",
};

export const label = (map: Record<string, string>, key: string | null | undefined) =>
  key ? map[key] ?? key : "—";

export const fmtTime = (iso: string | null | undefined) => {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("ko-KR", { hour12: false });
};
