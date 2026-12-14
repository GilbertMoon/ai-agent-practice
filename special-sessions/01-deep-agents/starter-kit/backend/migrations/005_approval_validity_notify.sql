-- 승인 요청 유효시간·승인 직전 재검증·승인 대기 알림(선택 확장). 기존 행·데이터는 지우지 않는다.
SET search_path = ss01_safetymate, public;

-- 1) 승인 요청: 만료 시각, 요청 당시 이벤트의 판단 필드 해시, 종료 사유
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS expires_at timestamptz;
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS event_material_hash text;
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS closed_reason text;      -- EXPIRED | MATERIAL_CHANGE | EVENT_RESOLVED | NEWER_VERSION
ALTER TABLE approvals ADD COLUMN IF NOT EXISTS superseded_by_version int;

-- 상태에 EXPIRED 추가(이미 추가돼 있으면 건너뛴다)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
                 JOIN pg_namespace n ON n.oid = t.relnamespace
                 WHERE n.nspname = 'ss01_safetymate' AND t.relname = 'approvals'
                   AND c.conname = 'approvals_status_check' AND pg_get_constraintdef(c.oid) LIKE '%EXPIRED%') THEN
    ALTER TABLE approvals DROP CONSTRAINT IF EXISTS approvals_status_check;
    ALTER TABLE approvals ADD CONSTRAINT approvals_status_check CHECK
      (status IN ('PENDING_APPROVAL','APPROVED','REJECTED','EXECUTED','FAILED','SUPERSEDED','EXPIRED'));
  END IF;
END $$;

-- 2) 만료된 승인 요청의 실행은 '새 사례 만들기'(-Renew)로 같은 버전을 다시 분석할 수 있게 한다.
--    runs.closed_reason='APPROVAL_EXPIRED'인 실행은 같은 버전의 활성 실행 1건 규칙에서 뺀다.
ALTER TABLE runs ADD COLUMN IF NOT EXISTS closed_reason text;
CREATE UNIQUE INDEX IF NOT EXISTS runs_one_active_per_event_version_v2
  ON runs (user_id, event_id, event_version)
  WHERE path <> 'baseline' AND status <> 'FAILED' AND closed_reason IS DISTINCT FROM 'APPROVAL_EXPIRED';
DROP INDEX IF EXISTS runs_one_active_per_event_version;   -- 위 v2 인덱스가 같은 규칙 + 만료 예외를 대신한다

-- 3) 승인 대기 알림(알림 상태는 승인 상태와 분리한다). 승인 요청 1건당 알림 1건.
CREATE TABLE IF NOT EXISTS notifications (
  notification_id uuid PRIMARY KEY,
  approval_id     uuid NOT NULL UNIQUE REFERENCES approvals(approval_id),
  user_id         text NOT NULL,
  request_ref     text NOT NULL,                 -- 화면·Slack에 보이는 짧은 요청 번호(R-xxxxxx)
  mode            text NOT NULL CHECK (mode IN ('off','preview','relay')),
  status          text NOT NULL CHECK (status IN ('PENDING','PREVIEW','SENT','FAILED','UNKNOWN','SKIPPED')),
  attempts        int  NOT NULL DEFAULT 0,
  last_error      text,                          -- 비밀값 없이 오류 종류만
  payload         jsonb NOT NULL,                -- 최소 요약(개인정보·원문·토큰·Trace 링크 없음)
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  sent_at         timestamptz
);
CREATE INDEX IF NOT EXISTS notifications_user_idx ON notifications (user_id, created_at DESC);
