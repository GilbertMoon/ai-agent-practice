-- SS01 SafetyMate 전용 스키마. 기존 스키마·테이블은 건드리지 않는다(CREATE ... IF NOT EXISTS만 사용, DROP 없음).
-- 벡터 차원 1536 = text-embedding-3-small 실제 출력 차원(V01에서 실제 호출로 확인).
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS ss01_safetymate;
CREATE SCHEMA IF NOT EXISTS ss01_checkpoints;   -- LangGraph PostgresSaver 전용
SET search_path = ss01_safetymate, public;

-- ---------- 코퍼스 ----------
CREATE TABLE IF NOT EXISTS documents (
  document_id   text PRIMARY KEY,
  title         text NOT NULL,
  publisher     text NOT NULL,
  category      text NOT NULL,
  source_url    text NOT NULL,
  sha256        text,
  pages_total   int,
  version       text NOT NULL DEFAULT 'v1',
  status        text NOT NULL DEFAULT 'INDEXED',   -- INDEXED | NO_TEXT | MISSING
  indexed_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS chunks (
  chunk_id        text PRIMARY KEY,
  document_id     text NOT NULL REFERENCES documents(document_id),
  page            int NOT NULL,
  ordinal         int NOT NULL,
  content         text NOT NULL,
  content_hash    text NOT NULL,
  embedding       vector(1536),
  embedding_model text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (document_id, content_hash)
);
-- 거리 함수(<=> cosine)와 operator class(vector_cosine_ops)를 일치시킨다.
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunks_document_idx ON chunks (document_id);

-- ---------- 사용자·기존 안전관리 문서(합성) ----------
CREATE TABLE IF NOT EXISTS user_profiles (
  user_id        text PRIMARY KEY,
  display_name   text NOT NULL,
  profile        jsonb NOT NULL,
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS assessments (
  assessment_id  text PRIMARY KEY,
  user_id        text NOT NULL REFERENCES user_profiles(user_id),
  issue_key      text NOT NULL,
  title          text NOT NULL,
  status         text NOT NULL CHECK (status IN ('CURRENT','NEEDS_REVIEW','RESOLVED')),
  body           jsonb NOT NULL,
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, issue_key)
);

-- ---------- 이벤트 ----------
CREATE TABLE IF NOT EXISTS events (
  event_id       text NOT NULL,
  version        int  NOT NULL,
  content_hash   text NOT NULL,
  material_hash  text NOT NULL,
  event_type     text NOT NULL,
  payload        jsonb NOT NULL,
  source_file    text,
  received_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (event_id, version)
);
CREATE INDEX IF NOT EXISTS events_content_hash_idx ON events (content_hash);

-- ---------- 실행 ----------
CREATE TABLE IF NOT EXISTS runs (
  run_id         uuid PRIMARY KEY,
  user_id        text NOT NULL REFERENCES user_profiles(user_id),
  event_id       text NOT NULL,
  event_version  int  NOT NULL,
  status         text NOT NULL CHECK (status IN ('QUEUED','RUNNING','WAITING_APPROVAL','COMPLETED','FAILED')),
  path           text NOT NULL CHECK (path IN ('deterministic','agent','baseline')),
  decision       text CHECK (decision IN ('ACTION','SILENT','HOLD')),
  reason_code    text,
  decision_json  jsonb,
  todos          jsonb NOT NULL DEFAULT '[]'::jsonb,
  thread_id      text,
  workspace      text,
  error          jsonb,
  usage          jsonb,
  trace          jsonb,
  created_at     timestamptz NOT NULL DEFAULT now(),
  started_at     timestamptz,
  finished_at    timestamptz,
  FOREIGN KEY (event_id, event_version) REFERENCES events(event_id, version)
);
-- 같은 사용자·이벤트 버전에 대한 동시/중복 실행 방지(비교 실험용 baseline 실행은 제외).
-- 실패(FAILED)한 실행은 기록으로 남기고, 명시적 재시도(-RetryFailed)로 같은 버전의 새 실행을 만들 수 있게 제외한다.
CREATE UNIQUE INDEX IF NOT EXISTS runs_one_active_per_event_version
  ON runs (user_id, event_id, event_version) WHERE path <> 'baseline' AND status <> 'FAILED';
CREATE INDEX IF NOT EXISTS runs_user_idx ON runs (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS run_events (
  run_id     uuid NOT NULL REFERENCES runs(run_id),
  seq        int  NOT NULL,
  type       text NOT NULL,
  payload    jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, seq)
);

CREATE TABLE IF NOT EXISTS evidence (
  run_id      uuid NOT NULL REFERENCES runs(run_id),
  chunk_id    text NOT NULL REFERENCES chunks(chunk_id),
  rank        int  NOT NULL,
  score       double precision NOT NULL,
  query       text NOT NULL,
  agent       text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, chunk_id)
);

CREATE TABLE IF NOT EXISTS reports (
  run_id      uuid PRIMARY KEY REFERENCES runs(run_id),
  markdown    text NOT NULL,
  validation  jsonb NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);

-- 사용자·이벤트별 이전 처리 상태(이전 버전, 마지막 판단). 재시작 후에도 유지된다.
CREATE TABLE IF NOT EXISTS user_event_state (
  user_id        text NOT NULL REFERENCES user_profiles(user_id),
  event_id       text NOT NULL,
  last_version   int  NOT NULL,
  material_hash  text NOT NULL,
  last_decision  text NOT NULL,
  last_run_id    uuid NOT NULL REFERENCES runs(run_id),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, event_id)
);

-- ---------- 승인 / Mock Outbox ----------
CREATE TABLE IF NOT EXISTS approvals (
  approval_id    uuid PRIMARY KEY,
  run_id         uuid NOT NULL UNIQUE REFERENCES runs(run_id),
  user_id        text NOT NULL REFERENCES user_profiles(user_id),
  event_id       text NOT NULL,
  event_version  int  NOT NULL,
  action_name    text NOT NULL,
  action_args    jsonb NOT NULL,
  payload_hash   text NOT NULL,
  status         text NOT NULL CHECK (status IN ('PENDING_APPROVAL','APPROVED','REJECTED','EXECUTED','FAILED','SUPERSEDED')),
  comment        text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  decided_at     timestamptz,
  executed_at    timestamptz
);

CREATE TABLE IF NOT EXISTS outbox (
  outbox_id     uuid PRIMARY KEY,
  approval_id   uuid NOT NULL UNIQUE REFERENCES approvals(approval_id),   -- 승인 1건당 최대 1회 기록
  run_id        uuid NOT NULL REFERENCES runs(run_id),
  user_id       text NOT NULL,
  channel       text NOT NULL,
  payload       jsonb NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);
