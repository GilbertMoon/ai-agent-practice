-- Reverse of 005_gate_c_search_tie_break.sql: restores the 002 definition of poc_match_active_chunks (no id
-- tie-break). Run in ONE transaction. No table or row is touched; privileges stay as they are.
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
  order by c.embedding <=> query_embedding
  limit least(greatest(match_count, 1), 10)
$$;
