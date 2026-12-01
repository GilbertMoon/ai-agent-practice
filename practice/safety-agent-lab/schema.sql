CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS documents (
  id text PRIMARY KEY,
  category text NOT NULL CHECK(category IN ('fall','equipment','management','accidents')),
  title text NOT NULL, source_url text NOT NULL,
  active_version bigint
);
CREATE TABLE IF NOT EXISTS versions (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  document_id text NOT NULL REFERENCES documents(id),
  sha256 text NOT NULL, processing_version text NOT NULL,
  file_path text NOT NULL, created_at timestamptz DEFAULT now(),
  UNIQUE(document_id,sha256,processing_version),
  UNIQUE(document_id,id)
);
DO $$ BEGIN
  IF NOT EXISTS (
    SELECT FROM pg_constraint WHERE conrelid='public.documents'::regclass
      AND conname='documents_active_version_same_document'
  ) THEN
    ALTER TABLE documents ADD CONSTRAINT documents_active_version_same_document
      FOREIGN KEY (id, active_version) REFERENCES versions(document_id,id);
  END IF;
END $$;
CREATE TABLE IF NOT EXISTS pages (
  version_id bigint REFERENCES versions(id), page int CHECK(page>0),
  raw_text text NOT NULL, PRIMARY KEY(version_id,page)
);
CREATE TABLE IF NOT EXISTS chunks (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  version_id bigint NOT NULL, page int NOT NULL, chunk_index int NOT NULL CHECK(chunk_index>=0),
  content text NOT NULL, embedding vector(1536) NOT NULL,
  FOREIGN KEY(version_id,page) REFERENCES pages(version_id,page),
  UNIQUE(version_id,page,chunk_index)
);
CREATE TABLE IF NOT EXISTS pipeline_runs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  document_id text NOT NULL, action text NOT NULL, status text NOT NULL,
  detail jsonb NOT NULL, created_at timestamptz DEFAULT now()
);
CREATE TABLE IF NOT EXISTS agent_runs (
  trace_id text PRIMARY KEY, question text NOT NULL, result jsonb NOT NULL,
  created_at timestamptz DEFAULT now()
);
CREATE TABLE IF NOT EXISTS evaluation_runs (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dataset_sha text NOT NULL, result jsonb NOT NULL, created_at timestamptz DEFAULT now()
);
CREATE TABLE IF NOT EXISTS feedback (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  trace_id text REFERENCES agent_runs(trace_id), helpful boolean,
  note text, created_at timestamptz DEFAULT now()
);

-- The startup script provisions safety_reader with a generated password first.
CREATE TABLE IF NOT EXISTS lab_budget (
  id smallint PRIMARY KEY CHECK(id=1),
  max_calls bigint NOT NULL CHECK(max_calls>=0),
  used_calls bigint NOT NULL DEFAULT 0 CHECK(used_calls>=0)
);
INSERT INTO lab_budget(id,max_calls) VALUES(1,1500) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS lab_usage (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  trace_id text,
  kind text NOT NULL CHECK(kind IN (
    'ingestion_embedding_calls','query_embedding_calls','llm_generation_calls',
    'failed_calls','retry_calls','input_tokens','output_tokens'
  )),
  amount bigint NOT NULL CHECK(amount>=0),
  simulated boolean NOT NULL DEFAULT true CHECK(simulated),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS lab_usage_trace_idx ON lab_usage(trace_id);

CREATE OR REPLACE FUNCTION reserve_safety_call(call_kind text, call_trace text)
RETURNS boolean
LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
  IF call_kind NOT IN ('ingestion_embedding_calls','query_embedding_calls','llm_generation_calls') THEN
    RAISE EXCEPTION 'Invalid call type';
  END IF;
  UPDATE public.lab_budget SET used_calls=used_calls+1 WHERE id=1 AND used_calls<max_calls;
  IF NOT FOUND THEN
    RETURN false;
  END IF;
  INSERT INTO public.lab_usage(kind,trace_id,amount) VALUES(call_kind, call_trace, 1);
  RETURN true;
END $$;

-- Allow the otherwise read-only MCP account to reserve query telemetry only.
CREATE OR REPLACE FUNCTION reserve_safety_query(call_trace text)
RETURNS boolean
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$ SELECT public.reserve_safety_call('query_embedding_calls', call_trace) $$;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON FUNCTION reserve_safety_call(text,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION reserve_safety_query(text) FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO safety_reader;
GRANT SELECT ON documents,versions,pages,chunks TO safety_reader;
GRANT EXECUTE ON FUNCTION reserve_safety_query(text) TO safety_reader;
