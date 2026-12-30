# Chapter 10 — PDF 원문 연결·권한·통합 검증 Gate

> Chapter 01~09 PDF 출처 정보의 최종 서비스 인계 검증. 로컬 합성 Fixture와 실제 Supabase/Storage/LIVE를 엄격히 구분한다. 이 문서는 검증 절차이며 실제 실행 증거가 아니다.

## 서비스 응답 계약

\`/api/query\`의 각 \`sources\` 항목은 검색·검증된 \`document_id\`, \`chunk_id\`, \`page\`, \`version\`, \`source\`를 기반으로 원문과 연결한다. 없는 메타데이터나 임의 페이지를 생성하지 않는다. 사용자에게 보여줄 PDF 링크는 서버가 해당 사용자의 문서 접근 권한을 재검증한 뒤에만 발급한다. 원본 Storage 경로와 signed URL은 로그·공유 trace에 기록하지 않는다. 만료된 URL은 재인증 후 재발급하며 클라이언트가 권한을 추측하지 않는다.

**현 구현 경계:** \`lesson25_lab.py\`는 합성 검색 결과를 반환한다. \`lesson25_api.py\`의 임시 토큰은 실제 Supabase Auth가 아니다. 실제 PDF Storage 업로드, signed URL 발급, 브라우저 페이지 점프, DB RLS, 원격 MCP, LIVE LLM은 별도 구현·승인·검증 전까지 NOT_VERIFIED/HOLD다.

## trace와 출처의 분리

- \`trace_id\`: 한 API 요청의 상관관계 ID.
- \`evidence_trace\`: Chapter 09의 specialist 역할별 호출, tool, status, 오류 및 후보 출처 식별자를 담는 감사 이력. 각 항목에 동일한 \`trace_id\`를 연결한다.
- \`sources\`: 최종 답변 검증을 통과한 인용 목록. \`evidence_trace\`의 후보 출처 전체를 최종 인용으로 취급하지 않는다.
- \`single\` Harness는 specialist 작업을 실행하지 않으므로 \`evidence_trace=[]\`다. \`sequential/parallel\` 전략은 specialist trace를 반환할 수 있다.
- trace에는 문서 본문, 사용자 질문, 토큰, API 키, DB 연결 문자열, Storage 경로 및 signed URL을 기록하지 않는다.

## 단계별 검증

1. **정적 계약:** Chapter 09의 \`provenance_validation_addendum.md\`와 Chapter 10 API의 \`sources\` 및 \`evidence_trace\` 구조를 대조한다.
2. **로컬 API:** \`python -m unittest -v test_lesson25_lab\`, \`python lesson25_lab.py evaluate\`. 미인증 401, 교차 사용자 403, LIVE 422, 정상/보류 응답, trace_id와 전문 역할 trace의 연결을 확인한다.
3. **원문 연결:** 승인된 테스트 PDF의 document_id → chunk_id → page → source → Storage object 경로를 DB와 대조한다. SHA256 및 활성 버전을 확인한다. 일치하지 않으면 링크를 발급하지 않는다.
4. **권한:** 사용자 A만 접근 가능한 PDF를 사용자 B가 URL, API, Storage 경로로 요청한다. 전 경로 차단 여부와 signed URL 만료·재발급·폐기 정책을 확인한다.
5. **페이지 이동:** 인용 페이지와 실제 PDF 뷰어 페이지(1-based/0-based 변환 포함)를 대조한다. 페이지 누락·범위 초과 시 링크를 제공하지 않고 보류한다.
6. **문서 교체:** 후보 버전 검증→활성 전환→구버전 인용 처리→롤백을 확인한다. 합성 ManifestStore 결과와 실제 DB 원자적 전환을 혼동하지 않는다.
7. **AgentOps:** trace_id와 검증된 출처 식별자만 최소 기록한다. 원문·비밀값·signed URL은 trace와 로그에 수집하지 않는다. 실제 usage·비용·지연은 provider/운영 측정 후 기록한다.
8. **릴리스 Gate:** 로컬, 데이터, 배포, 운영, 학생 전환의 각 Gate에 실제 증거를 연결한다. 하나라도 미검증이면 운영 배포 및 실서비스 완료 판정을 HOLD한다.

## 실행 증거 표

| 항목 | 상태 | 커밋/환경 | 실제 증거 |
|---|---|---|---|
| 로컬 단위·API 테스트 24건 | NOT_RUN | 미기록 | |
| PDF ID·페이지·SHA256 일치 | NOT_RUN | 미기록 | |
| Supabase Auth·RLS·Storage | HOLD | 별도 승인 필요 | |
| signed URL·만료·원문 페이지 이동 | NOT_RUN | 미기록 | |
| 활성 버전 전환·롤백 | NOT_RUN | 미기록 | |
| LIVE·MCP·브라우저 E2E | HOLD | 별도 승인 필요 | |
| CI·Preview·배포·AgentOps | NOT_RUN | 미기록 | |

**판정:** PASS는 실제 출력과 기대 결과가 일치하고 증거가 보존된 경우만, FAIL은 불일치 또는 보안 위반, NOT_RUN은 실행하지 않은 경우, HOLD는 승인·환경 대기다. 운영 DB에서 검증용 DDL/DML을 실행하지 않는다. 오류 시 무조건 재실행하지 않고 중단·원인 확인·복구 절차를 따른다.
