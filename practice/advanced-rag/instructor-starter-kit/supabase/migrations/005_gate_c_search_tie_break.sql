-- Gate C retrieval: deterministic tie-break for poc_match_active_chunks (same rule as Gate B poc_match_chunks).
-- Apply AFTER 002_gate_c_documents.sql (and after 003/004 if they are installed), in ONE transaction. Idempotent: re-running it gives the same function.
-- Reverse: supabase/migrations/005_gate_c_search_tie_break.rollback.sql (restores the 002 definition).
--
-- 002 is already applied in existing installs, so it is not edited: new and existing installs both reach the same
-- function by applying 002 ... 005 in order (docs/gate_c_search_tie_break.md).
--
-- Only the ORDER BY changes: chunks at the same distance are returned in id order, so the same query on the same data
-- always gives the same rows in the same order, also at the match_count boundary.
-- Unchanged: signature, returned columns and types, the ACTIVE-only / include_legacy filter, the 1..10 match_count
-- clamp, LANGUAGE sql STABLE SECURITY INVOKER, search_path, and the privileges (CREATE OR REPLACE keeps the existing
-- grants; the REVOKE/GRANT below restate the 002 grants and widen nothing, but they do remove an EXECUTE grant to
-- PUBLIC/anon/authenticated that someone added by hand after 002). No table or row is touched.
-- Not changed here (separate items): poc_match_active_chunks_multi (003) and poc_match_hybrid (004).
set search_path = public, extensions;

create or replace function public.poc_match_active_chunks(query_embedding vector(1536), match_count integer default 4,
                                                          include_legacy boolean default true)
returns table(id text, source text, page integer, content text, similarity double precision, document_id text,
              document_key text, version integer)
language sql stable security invoker set search_path = public, extensions as $$
  select c.id, c.source, c.page, c.content, 1 - (c.embedding <=> query_embedding), c.document_id, d.document_key, d.version
  from public.poc_chunks c
  left join public.poc_documents d on d.doc_id = c.document_id
  where (c.document_id is not null and c.is_active is true and d.state = 'ACTIVE')
     or (include_legacy and c.document_id is null)
  order by c.embedding <=> query_embedding, c.id
  limit least(greatest(match_count, 1), 10)
$$;

revoke execute on function public.poc_match_active_chunks(vector, integer, boolean) from public, anon, authenticated;
grant execute on function public.poc_match_active_chunks(vector, integer, boolean) to service_role;
