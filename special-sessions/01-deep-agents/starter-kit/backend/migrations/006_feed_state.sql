-- (선택 심화) 외부 공지 수집기 상태. 기존 테이블은 건드리지 않는다(CREATE ... IF NOT EXISTS만, DROP 없음).
-- feed_sources: 출처별 마지막 성공 시각·커서·연속 실패·기준선(baseline) 완료 여부
-- feed_items  : 출처 항목(source_key, external_id)의 버전별 기록. 수집기가 버전을 매긴다(피드에는 버전이 없다).
SET search_path = ss01_safetymate, public;

CREATE TABLE IF NOT EXISTS feed_sources (
  source_key            text PRIMARY KEY,
  url                   text NOT NULL,
  kind                  text NOT NULL,                 -- rss | fixture
  last_attempt_at       timestamptz,
  last_success_at       timestamptz,
  last_cursor           text,                          -- 지금까지 본 가장 늦은 게시·갱신 시각(ISO 8601)
  last_error            text,                          -- 비밀 값 없는 짧은 오류 요약
  consecutive_failures  int NOT NULL DEFAULT 0,
  baseline_done         boolean NOT NULL DEFAULT false,
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS feed_items (
  source_key     text NOT NULL REFERENCES feed_sources(source_key),
  external_id    text NOT NULL,                        -- guid 또는 link(없으면 제목 해시)
  event_id       text NOT NULL,                        -- EXT-<source_key>-<external_id 해시 12자>
  version        int  NOT NULL,
  content_hash   text NOT NULL,
  material_hash  text NOT NULL,
  published_at   timestamptz,
  updated_at     timestamptz,
  first_seen_at  timestamptz NOT NULL DEFAULT now(),
  last_seen_at   timestamptz NOT NULL DEFAULT now(),
  status         text NOT NULL,                        -- 이벤트 상태 OPEN | RESOLVED
  change_kind    text NOT NULL,                        -- BASELINE | NEW | NON_MATERIAL | MATERIAL | RESOLVED
  needs_review   boolean NOT NULL DEFAULT false,       -- 키워드 분류 실패(미분류) → 사람이 확인
  dispatched_to  text,                                 -- 전달한 사용자(없으면 NULL = 기록만)
  dispatch_result text,
  UNIQUE (source_key, external_id, version)
);
CREATE INDEX IF NOT EXISTS feed_items_event_idx ON feed_items (event_id, version);
