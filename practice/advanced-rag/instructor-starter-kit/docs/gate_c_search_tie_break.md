# Gate C 검색 동점 처리 — `005_gate_c_search_tie_break.sql`

Gate C 검색 함수 `poc_match_active_chunks`는 거리가 같은 청크를 어떤 순서로 돌려줄지 정해 두지 않았습니다. 그래서 같은 질문과 같은 데이터라도 동점 청크의 순서나, `match_count` 경계에서 어느 동점 청크가 포함되는지가 달라질 수 있었습니다. Gate B `poc_match_chunks`(`supabase/schema.sql`)와 같은 규칙으로 정렬 조건에 `c.id`를 추가합니다.

```sql
order by c.embedding <=> query_embedding, c.id
```

## 1. 왜 002를 고치지 않고 005를 추가하는가

기존 설치 환경에는 `002_gate_c_documents.sql`이 이미 적용되어 있습니다. 002 파일을 고쳐도 그 DB의 함수는 바뀌지 않습니다. 이 Kit의 후속 SQL(003, 004)도 "002 함수는 바꾸지 않는다"는 원칙으로 번호를 붙여 추가해 왔습니다. 그래서 002는 그대로 두고, 함수만 다시 정의하는 005를 추가합니다.

신규 설치와 기존 설치 모두 002 → 003 → 004 → 005 순서로 적용하면 같은 함수가 됩니다. 아래 로컬 시험에서 두 경로의 함수 정의, 속성, 권한이 같은지 확인합니다.

## 2. 바뀌는 것과 바뀌지 않는 것

바뀌는 것은 `ORDER BY` 한 줄뿐입니다. 거리가 같으면 `id` 순서로 돌려줍니다.

ID 순서는 DB 정렬 규칙(collation)에 따른 고정된 문자열 순서입니다. 페이지 순서나 청크 순서가 아닙니다. 실제 청크 ID(`<sha256>:<page>:<n>`)는 숫자를 0으로 채우지 않으므로, 예를 들어 `…:10:0`이 `…:2:0`보다 앞에 올 수 있습니다. 같은 DB에서는 순서가 항상 같지만, collation이 다른 DB(C, en_US 등)끼리는 동점 구간의 순서가 다를 수 있습니다.

다음은 바뀌지 않습니다.

- ACTIVE 문서 버전만 검색합니다. SUPERSEDED·PROCESSING 버전의 청크는 제외됩니다.
- `include_legacy` 옵션이 그대로입니다. 기본값 `true`이면 Gate B 행(`document_id IS NULL`)을 포함하고, `false`이면 제외합니다.
- `match_count`는 1~10으로 제한되고 기본값은 4입니다.
- 함수 이름, 인자, 반환 필드, 자료형이 그대로입니다.
- `LANGUAGE sql STABLE SECURITY INVOKER`와 `search_path = public, extensions` 설정이 그대로입니다.
- 실행 권한은 함수 소유자와 `service_role`만 가집니다(PUBLIC·anon·authenticated 없음). `CREATE OR REPLACE`는 기존 권한을 유지하며, 005의 `REVOKE`/`GRANT`는 002와 같은 권한을 다시 적을 뿐 넓히지 않습니다. 단, 002 이후 누군가 `PUBLIC`·`anon`·`authenticated`에 실행 권한을 직접 추가했다면 005가 그 권한을 다시 회수합니다.
- 테이블과 행을 바꾸지 않습니다. 문서 상태 전이 함수(`poc_register_document`, `poc_store_chunks`, `poc_activate_document`)도 그대로입니다.

다음은 이번 범위에 포함하지 않습니다. 같은 문제가 있는지는 별도 항목으로 검토합니다.

- `poc_match_active_chunks_multi`(003)
- `poc_match_hybrid`(004)의 vector 채널

## 3. 적용 절차

**실제 Supabase에는 교수자 승인 후, 개발/스테이징 DB에서 먼저 적용합니다.** 이 PR에서는 실제 Supabase에 적용하지 않았습니다.

### 3-1. 기존 설치 환경

002(필요하면 003, 004까지)가 이미 적용된 DB입니다.

1. 적용 전 현재 정의를 확인합니다.

   ```sql
   select pg_get_functiondef('public.poc_match_active_chunks(vector, integer, boolean)'::regprocedure);
   ```

2. SQL Editor에서 `supabase/migrations/005_gate_c_search_tie_break.sql`을 한 번 실행합니다. 함수 정의만 바꾸고 데이터는 건드리지 않습니다.
3. 4장의 확인 조회를 실행합니다.

### 3-2. 신규 설치 환경

1. `supabase/schema.sql`을 적용합니다.
2. `002_gate_c_documents.sql`을 적용합니다.
3. 필요한 경우 003, 004를 적용합니다.
4. `005_gate_c_search_tie_break.sql`을 적용합니다.
5. 4장의 확인 조회를 실행합니다.

### 3-3. 되돌리기

`supabase/migrations/005_gate_c_search_tie_break.rollback.sql`은 002의 함수 정의(동점 처리 없음)로 되돌립니다. 데이터와 권한은 바꾸지 않습니다. 005를 다시 적용해도 결과는 같습니다.

## 4. 적용 후 확인 조회

읽기 전용 조회입니다.

```sql
-- 1이면 동점 처리 정의가 적용되어 있음
select (pg_get_functiondef('public.poc_match_active_chunks(vector, integer, boolean)'::regprocedure)
        like '%order by c.embedding <=> query_embedding, c.id%')::int as tie_break_applied;

-- 속성·권한: prosecdef = false(SECURITY INVOKER), provolatile = 's'(STABLE), 실행 권한은 함수 소유자와 service_role만
select p.prosecdef, p.provolatile, p.proconfig, p.proacl
from pg_proc p where p.oid = 'public.poc_match_active_chunks(vector, integer, boolean)'::regprocedure;
```

## 5. 로컬 시험

로컬 시험은 `tests/test_gate_c_tie_break_pg.py`에 있습니다. 실제 PostgreSQL + pgvector 임시 클러스터를 만들어 이 Kit의 SQL 파일을 실행하고, 함수가 돌려준 행과 순서를 확인합니다. SQL 문자열이 들어 있는지만 보는 시험이 아닙니다.

- 클러스터는 127.0.0.1, 임의 포트, 임시 폴더에서 동작하고 시험이 끝나면 삭제됩니다.
- PostgreSQL 바이너리와 pgvector가 없으면 시험은 SKIP(NOT_RUN)됩니다. 통과로 세지 않습니다. `REQUIRE_PG_TESTS=1`이면 SKIP 대신 실패합니다. GitHub Actions의 Starter Kit 회귀 job은 pgvector를 설치하고 이 값을 켜서 실행합니다.
- 클러스터는 `--locale=C`로 만듭니다. 시험의 기대 순서(Python `sorted()`)는 이 바이트 순서에서만 DB 순서와 같습니다.
- 바이너리 위치는 `PG_BIN`, `C:\Program Files\PostgreSQL\*\bin`, `/usr/lib/postgresql/*/bin` 순서로 찾습니다.

```powershell
cd practice/advanced-rag/instructor-starter-kit
.\.venv\Scripts\python.exe -m pytest tests/test_gate_c_tie_break_pg.py -q -rs
```

시험은 두 가지 설치 경로를 모두 확인합니다.

- 기존 설치: 데이터를 먼저 넣은 뒤 005를 적용합니다.
- 신규 설치: 005까지 적용한 뒤 데이터를 넣습니다.

확인하는 항목은 다음과 같습니다.

- 거리가 다르면 거리 순서로 정렬됩니다. ID 순서가 거리 순서와 반대인 데이터로 확인합니다.
- 거리가 같으면 ID 순서로 정렬됩니다. 15개 행이 정확히 같은 거리(1.0)를 갖는 데이터로 확인합니다.
- Top-K 경계가 동점 구간 안에 있을 때는 ID가 가장 작은 행이 선택됩니다.
- 같은 세션, 새 세션, 반복 실행에서 결과가 같습니다.
- 같은 데이터에서 002 정의가 동점 구간을 ID 순서로 돌려주지 않았음을 기록합니다. 이 기록으로 시험이 동점 처리 누락을 구분할 수 있음을 확인합니다.
- ACTIVE 문서만 검색되고 SUPERSEDED·PROCESSING 문서는 제외됩니다. 이 확인에는 질의 벡터와 똑같은 청크를 사용합니다. `is_active = true`이지만 문서가 ACTIVE가 아닌 청크도 직접 넣어, `c.is_active` 조건이 아니라 `d.state = 'ACTIVE'` 조건 자체가 동작하는지 확인합니다.
- 레거시 행은 기본값에서 포함되고, `include_legacy = false`이면 제외됩니다.
- `match_count`는 -5, 0, 1, 4, 10, 11, 1000, NULL에서 모두 002와 같은 개수를 돌려주고, 기본값은 4입니다.
- `anon`, `authenticated`는 실행할 수 없고 `service_role`은 실행할 수 있습니다. 실행 권한을 받아도 테이블 권한이 없으면 거부됩니다(SECURITY INVOKER).
- 기존 설치와 신규 설치의 함수 정의, 속성, 권한이 같습니다.
- 002 대비 바뀐 것은 정렬 조건뿐입니다.
- rollback으로 002 정의가 그대로 복원되고, 005를 다시 적용할 수 있습니다.
- 기존 설치에서 005를 적용하기 직전과 직후에 `poc_chunks`·`poc_documents`·`poc_uploads`의 모든 행, 모든 열(003·004 열 포함)이 같습니다. 다시 적용해도 같습니다.

## 6. 실행 계획(EXPLAIN)

로컬 환경은 PostgreSQL 18.6과 pgvector 0.8.7이고, 시험 데이터는 19행입니다. 함수 본문을 펼친 질의로 `EXPLAIN (COSTS OFF)`를 비교했습니다.

- **벡터 인덱스가 없을 때(현재 Kit 스키마):** 002와 005 모두 `Limit → Sort → Hash Left Join → Seq Scan`입니다. 차이는 `Sort Key`에 `c.id`가 추가된 것뿐입니다.
- **임시 HNSW 인덱스를 만들고 `enable_seqscan = off`로 둘 때:** 두 정의 모두 벡터 인덱스를 쓰지 않고 `Bitmap Heap Scan → Sort`로 동작합니다. 이 경우에도 차이는 `Sort Key`의 `c.id`뿐입니다.

이 결과는 소규모 데이터의 계획 구조만 보여 줍니다. 대규모 데이터에서 실행 시간이나 인덱스 사용이 같다는 것은 측정하지 않았습니다. 나중에 벡터 인덱스를 도입한다면, 정렬 조건이 두 개일 때 인덱스 순서 검색을 쓰지 못할 수 있으므로 그때 다시 측정합니다.
