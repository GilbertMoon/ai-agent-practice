# (선택 심화) 실제 외부 안전 공지 수집과 변경 감지

본 과정의 기본 실습은 `data/events/*.json` 합성 이벤트를 재생(replay)합니다. 이 문서는 그 이벤트를
**실제 공공기관 공지 피드에서 수집**해 만드는 선택 심화 과정입니다. 수업 필수 범위가 아니며, 키 없이 오프라인으로도 끝까지 실습할 수 있습니다.

## 1. 먼저 구분할 개념

| 구분 | 선택지 | 이 과정에서 |
|---|---|---|
| 데이터 출처 | 합성 JSON 재생 ↔ **실제 외부 수집** | 기본은 합성 스냅샷(`fixture`), 실제 출처는 직접 고를 때만 |
| 모델 실행 | 대본(fixture) 모델 ↔ 실제 API(live) | 데이터 출처와 **별개로** 고른다 |

- 두 축은 독립입니다. "실제 공지 + 대본 모델", "합성 공지 + 실제 모델" 모두 가능한 조합입니다.
- **이벤트는 판단을 시작시키는 신호**이고, **공개 PDF 7종은 판단 근거(검색 대상)** 입니다. 역할이 다릅니다.
- 수집한 공지 본문은 기본적으로 **벡터 DB(색인)에 넣지 않습니다.** 근거 문서와 섞이면 "공지가 공지를 근거로 삼는" 순환이 생기고, 출처 검증이 어려워집니다.

## 2. 출처 조사 결과 (접근일 2026-12-14)

조사 방법: 공식 안내 페이지 확인, robots.txt 확인, 인증 없는 GET 요청 몇 번으로 형식 확인(대량 수집 없음).

| 출처 | 주소 | 형식 | 키 필요 | 갱신 주기 | 이용 조건·robots | 확인 |
|---|---|---|---|---|---|---|
| 고용노동부 「알려드립니다」 RSS | https://www.moel.go.kr/rss/notice.do | RSS 2.0, UTF-8, 최신 10건 | 없음 | 명시 없음(게시 즉시 반영으로 보임. 접근일 기준 하루 몇 건) | robots.txt가 `/rss/`를 막지 않음. 저작권 표기 "All rights reserved", RSS 이용 조건은 따로 없음 | **VERIFIED** (200 응답, 10건 파싱, 기준선 수집 성공) |
| 고용노동부 「입법·행정예고」 RSS | https://www.moel.go.kr/rss/lawinfo.do | RSS 2.0, 최신 10건 | 없음 | 명시 없음 | 위와 같음 | **VERIFIED** (형식만 확인) |
| 고용노동부 「정책자료」 RSS | https://www.moel.go.kr/rss/policy.do | RSS 2.0, 최신 10건 | 없음 | 명시 없음 | 위와 같음 | 형식만 확인(수집기에 등록하지 않음) |
| 고용노동부 RSS 안내 페이지 | https://www.moel.go.kr/site/rss/rssList.do | HTML | - | - | 위 3종을 안내. 보도자료 RSS는 안내하지 않음 | 확인 |
| 한국산업안전보건공단 국내재해사례 게시판 조회 Open API (공공데이터포털) | https://www.data.go.kr/en/data/15121001/openapi.do | REST, JSON | **필요**(serviceKey, 활용신청) | 실시간(포털 표기) | 개발계정 호출 수 제한(상세 페이지 표기 1,000건, 운영계정 증설 신청 가능), 이용허락범위 제한 없음(포털 표기) | **NOT_VERIFIED** (키가 필요해 호출하지 않음) |
| 정책브리핑(korea.kr) 부처별 RSS | - | - | - | - | robots.txt는 대부분 허용 | **NOT_VERIFIED** (고용노동부 RSS 주소를 공식 안내에서 찾지 못함) |
| 고용노동부 보도자료 게시판 | https://www.moel.go.kr/news/enews/report/enewsList.do | HTML 목록 | 없음 | 수시 | 공식 RSS 확인 못 함. 페이지 긁기(스크래핑)는 HTML이 바뀌면 깨지므로 이 과정에서 쓰지 않음 | 사용 안 함 |

관찰한 실제 형식(고용노동부 RSS, 원문은 저장소에 보관하지 않음):

- 항목 요소: `title`, `link`, `description`, `dc:date` — **`guid`·`pubDate`가 없다.** 그래서 원문 ID는 `link`(게시글 번호 포함)를 쓴다.
- `dc:date`는 `2026-12-11 10:42:18`처럼 **시간대가 없다.** 수집기는 한국 시간(+09:00)으로 가정한다.
- `description`은 **제목과 같은 글자**다(본문 요약이 없다). 판단에 쓸 정보가 매우 적다.
- 응답에 `ETag`·`Last-Modified`가 없어 조건부 요청(바뀌었을 때만 받기)을 할 수 없다. 매번 전체(약 5 KB)를 받는다.
- 「알려드립니다」는 사업 공고·행정 안내가 대부분이라, 키워드 분류에서 거의 모두 **미분류(검토 필요)** 로 나온다(접근일 기준선 10건 모두 미분류).
  → 실제 공지 수집은 **파이프라인(수집·변경 감지·멱등)** 을 익히는 용도이고, 판단 품질 실습은 합성 이벤트가 더 적합하다.
  재해 사례처럼 판단 정보가 많은 출처가 필요하면 산업안전보건공단 Open API(키 필요)를 검토한다.

## 3. 수집 방식 비교

| 방식 | 장점 | 단점 | 이 과정 |
|---|---|---|---|
| Open API 폴링 | 구조화된 필드(JSON), 페이지·건수 지정, 안정적인 스키마 | 키 발급·보관 필요, 호출 수 제한, 키 유출 위험 | 문서로만 소개(키 필요) |
| RSS/Atom 폴링 | 키 불필요, 표준 형식, 가볍다 | 최신 N건만 보임, 필드가 적음(본문·버전 없음), 갱신 시각이 없는 경우가 많음 | **채택**(실제 출처) |
| 페이지 스크래핑(허용된 경우만) | 피드가 없을 때 유일한 방법 | HTML이 바뀌면 조용히 깨짐, robots·이용약관 확인 필요, 서버 부담 | 쓰지 않음 |

### 폴링의 감지 지연

수집기는 주기적으로 묻는(polling) 방식이라 새 공지를 **즉시** 알지 못합니다.

- 최대 지연 ≈ 수집 간격 + 처리 시간, 평균 지연 ≈ 간격의 절반. 간격 300초(기본)면 최대 약 5분 늦게 감지합니다.
- 피드가 최신 10건만 보여 주므로, **한 간격 동안 10건보다 많이 올라오면 일부를 놓칩니다.** 간격은 게시 빈도에 맞춰 정합니다.
- 실제 출처는 최소 60초 간격을 강제합니다(상대 서버 부담 방지). 오프라인 합성 피드는 제한이 없습니다.

## 4. 사용법

```powershell
# 오프라인(기본): 합성 스냅샷 3개를 차례로 — 외부 요청 없음, 격리 DB(*_offline), 대본 모델
.\scripts\collect-notices.ps1 -Once -Snapshot 1      # 기준선: 3건을 '이미 본 것'으로 기록(알림 없음)
.\scripts\collect-notices.ps1 -Once -Snapshot 2      # 신규 1 · 실질 변경 1 · 표기 변경 1 · 중복 1
.\scripts\collect-notices.ps1 -Once -Snapshot 3      # 해결 1 · 이전 버전(무시) 1 · 중복 2
.\scripts\collect-notices.ps1 -Watch -Snapshot 1 -Interval 5 -MaxCycles 3   # 3회 반복(Ctrl+C로 중지 가능)

# 전달(기본 꺼짐): 신규·실질 변경·해결을 담당자에게 넘겨 기존 사전 판단(pre_gate) → Deep Agent 흐름을 탄다
.\scripts\collect-notices.ps1 -Once -Snapshot 2 -DispatchUser u-construction

# 실제 외부 요청(직접 고를 때만). -Offline을 붙이면 '실제 공지 + 대본 모델 + 격리 DB'
.\scripts\collect-notices.ps1 -Source moel-notice -Once -Offline
```

마지막 줄: `COLLECT: PASS|FAIL — new X, changed Y, duplicate Z, stale W, failures F` (종료 코드 0 / 1).
`changed` = 실질 변경 + 해결 + 표기 변경. 새 항목이 없으면 "신규 0건"을 따로 출력합니다.

- 전달은 3교시 사전 판단(TODO 3-1)을 구현해야 동작합니다. 구현 전에는 수집·기록만 되고 전달은 대기(PENDING)로 남아, 구현 뒤 다음 수집 때 다시 시도합니다.
- 다른 출처를 쓰려면 `backend/app/feeds/collector.py`의 `REAL_SOURCES`에 키·URL·이름을 추가합니다(인증 없는 공식 피드만, robots·이용 조건 확인 후).

## 5. 변경 감지 규칙

항목은 `(출처 키, 원문 ID)`로 구분하고, 최신 기록과 비교합니다. 해시는 두 가지입니다.

- **원문 해시**(`feed_items.content_hash`): 정리 전 원문 문자열 그대로. HTML 강조·공백만 바뀌어도 달라진다.
- **판단 해시**(`material_hash`): 기존 `events.material_hash`(제목·업종·위험 유형·요약 등 판단 필드, 공백·대소문자 정규화).

| 분류 | 조건 | 결과 | 모델 호출 |
|---|---|---|---|
| 기준선 BASELINE | 첫 수집(출처별 1회)에 이미 목록에 있던 항목 | 기록 + 이벤트 v1 등록, 전달 안 함 | 0 |
| 신규 NEW | 처음 보는 원문 ID | 이벤트 v1 등록, (선택) 전달 | 전달 시 사용자별 판단 |
| 중복 DUPLICATE | 원문 해시가 최신과 같음 | 마지막 확인 시각만 갱신 | 0 |
| 이전 버전 STALE | 예전 버전 원문이 다시 옴, 또는 갱신 시각이 이미 본 것보다 이전 | 무시(버전 증가 없음) | 0 |
| 표기 변경 NON_MATERIAL | 원문 해시는 다르고 판단 해시는 같음 | 새 버전 등록(이력), **전달 안 함** | 0 |
| 실질 변경 MATERIAL | 판단 해시가 바뀜 | version+1 등록, (선택) 전달 | 전달 시 사용자별 판단 |
| 해결 RESOLVED | 실질 변경 중 상태가 OPEN→RESOLVED | version+1 등록(status=RESOLVED), (선택) 전달 | 전달 시 사용자별 판단 |

설계 선택

- **표기 변경은 새 버전으로 기록하되 전달하지 않습니다.** 수집 기록과 `events`의 버전 번호를 맞춰 이력을 남기면서 모델 호출을 확실히 0으로 만듭니다.
  혹시 전달되더라도 기존 사전 판단이 `NON_MATERIAL_CHANGE`(SILENT)로 끝내므로 이중 안전장치입니다(자동 검사로 확인).
- **해결 판정은 휴리스틱입니다.** 제목에 `해제`, `해결 완료`, `해결됨`, `상황 종료`, `종료 안내`, `조치 완료`, `복구 완료`가 있으면 RESOLVED로 봅니다.
  본문은 보지 않습니다(예: "문제 해결을 위한 교육"을 해결로 오인하지 않도록). 그래도 "사업 종료 안내" 같은 오탐은 가능합니다.
- **사라진 항목**(목록에서 밀려난 공지)은 아무것도 하지 않습니다. RSS는 최신 N건만 보여 주므로 '삭제'와 구분할 수 없습니다.
- 사용자에게 같은 공지가 두 번 가도 기존 `submit_event`의 멱등 규칙(같은 사용자·같은 버전 → 기존 실행 반환) 때문에 Agent 실행은 한 번입니다.

## 6. 첫 실행(기준선), 실패, 재시작

- **기준선**: 출처를 처음 수집할 때 지금 목록 전체를 '이미 본 것'으로 기록만 합니다. 그렇지 않으면 첫 실행에 과거 공지 10건이 한꺼번에 알림으로 나갑니다(알림 폭주).
  `--include-recent N`(스크립트 `-IncludeRecent N`)으로 최신 N건만 신규로 다룰 수 있습니다. 기준선은 **성공한 수집**에서만 완료로 표시합니다.
- **실패**(네트워크 오류, HTTP 오류, 빈 응답, 항목 0건, 형식 변경, 파싱 오류, 크기 초과): 이전 상태·이력은 그대로 두고
  `consecutive_failures`를 1 늘리고 `last_error`에 짧은 사유를 남깁니다(URL 쿼리 등 비밀 값이 들어갈 수 있는 부분은 지움). 다음 성공 때 0으로 돌아갑니다.
- **재시작**: 상태는 모두 DB(`feed_sources`, `feed_items`)에 있으므로 새 프로세스가 이어서 감지합니다. 같은 목록을 다시 받으면 모두 중복입니다.
- **전달 도중 중단**: 전달할 항목은 먼저 `PENDING`으로 기록한 뒤 전달합니다. 끊기면 다음 수집이 다시 전달하고, 멱등 규칙 덕분에 두 번 실행되지 않습니다.
- 네트워크: 시간 제한 10초, 재시도 최대 2회(1초·2초 지수 백오프, 5xx·429·빈 응답만), User-Agent `SafetyMate-SS01-education`(개인 정보 없음), 응답 최대 2 MB, 항목 최대 200건.
- 외부 XML은 `DOCTYPE`·`ENTITY` 선언이 있으면 읽지 않습니다(XXE·엔티티 폭탄 방지).

DB 테이블(마이그레이션 `006_feed_state.sql`, `CREATE ... IF NOT EXISTS`만 사용):
`feed_sources(source_key, url, kind, last_success_at, last_cursor, last_error, consecutive_failures, baseline_done, …)`,
`feed_items(source_key, external_id, event_id, version, content_hash, material_hash, published_at, updated_at, first_seen_at, last_seen_at, status, change_kind, needs_review, dispatched_to, dispatch_result)`, 고유키 `(source_key, external_id, version)`.

## 7. 정규화 규칙 (원문 → EventIn)

- 외부 텍스트는 **신뢰하지 않는 입력**입니다. 스크립트·스타일 블록과 HTML 태그를 지우고, 엔티티를 풀고, 제어 문자·방향 제어 문자를 지우고, 공백을 하나로 줄이고, 스키마 길이(제목 300, 요약 3000, 상세 6000, 비고 500자)로 자릅니다.
  원문 속 "지시문"은 그냥 글자이며 수집기는 아무것도 실행하지 않습니다(판단 단계의 프롬프트 주입 방어는 기존 Agent 규칙이 맡습니다).
- 링크는 `http`·`https`만 남깁니다.
- 판단 필드는 작은 키워드 표로만 정합니다(`backend/app/feeds/normalize.py`).

| 필드 | 규칙(예) |
|---|---|
| industry | 건설·공사·비계·타워크레인·굴착… → `construction` / 물류·창고·지게차·하역… → `logistics_warehouse` / 식품·배합기… → `food_manufacturing` / 제조·공장·프레스·도금… → `manufacturing` / 없음 → `미분류` |
| hazard_types | 추락·떨어짐 → 추락, 끼임·협착 → 끼임, 붕괴, 낙하, 충돌, 깔림, 질식(밀폐공간), 중독(유해가스), 감전, 화재·폭발, 화학물질 누출, 온열질환 |
| work_type | 비계·지게차·크레인·굴착·밀폐공간·용접·하역·타설·해체·고소작업 중 나온 단어 |
| equipment | 시스템 비계·지게차·타워크레인·이동식 크레인·고소작업대·프레스·컨베이어·배합기 |
| needs_review | 업종이 미분류이거나 위험 유형이 없으면 True(사람이 확인) — `feed_items.needs_review`, 비고에도 표시 |

빠진 필드 정책: 버전 없음 → 수집기가 1부터 매김 / 제목 없음 → `(제목 없음)` / 요약 없음 → 빈 문자열(본문 `content`가 있으면 그것을 요약으로) /
게시·갱신 시각 없음 → `published_at=null` / guid·link 모두 없음 → 제목+요약 해시를 원문 ID로(내용이 바뀌면 다른 항목으로 보일 수 있는 한계).

## 8. 원문과 변환 결과 나란히 보기 (합성 예시)

원문(합성 스냅샷 2의 항목, `data/fixtures/feeds/snapshot_2.xml`):

```xml
<item>
  <title>[합성] 물류창고 지게차 하역 중 보행자 충돌 주의</title>
  <link>https://example.invalid/safety-notices/view?id=fx-002</link>
  <guid isPermaLink="false">fx-002</guid>
  <description>&lt;p&gt;교육용 합성 공지입니다(실제 공지 아님). 물류창고 하역 구역에서 후진하던 지게차가 보행자와 충돌해 1명이 사망했습니다. 정정: 원인은 후진 경보장치 고장으로 확인되었습니다. 보행 통로 분리와 경보장치 작동을 점검하십시오.&lt;/p&gt;</description>
  <pubDate>Tue, 08 Dec 2026 10:00:00 +0900</pubDate>
  <dc:date>2026-12-08 10:00:00</dc:date>
</item>
```

변환 결과(EventIn, 스냅샷 1 대비 실질 변경이므로 version 2):

```json
{
  "event_id": "EXT-fixture-e8d1f7215948",
  "version": 2,
  "event_type": "official_notice",
  "synthetic": true,
  "source": "합성 공지 피드(교육용, 실제 공지 아님)",
  "published_at": "2026-12-08T10:00:00+09:00",
  "title": "[합성] 물류창고 지게차 하역 중 보행자 충돌 주의",
  "industry": "logistics_warehouse",
  "work_type": "지게차, 하역",
  "hazard_types": ["충돌"],
  "equipment": ["지게차"],
  "summary": "교육용 합성 공지입니다(실제 공지 아님). 물류창고 하역 구역에서 후진하던 지게차가 보행자와 충돌해 1명이 사망했습니다. 정정: 원인은 후진 경보장치 고장으로 확인되었습니다. 보행 통로 분리와 경보장치 작동을 점검하십시오.",
  "details": "",
  "status": "OPEN",
  "related_issue_id": null,
  "reporter_note": "외부 수집(신뢰하지 않는 입력) 원문ID=fx-002 게시=2026-12-08T10:00:00+09:00 갱신=- 분류=키워드 링크=https://example.invalid/safety-notices/view?id=fx-002"
}
```

(합성 데이터는 실제 피드 구조를 흉내 낸 것입니다. 실제 공지는 이용 조건상 원문을 저장소에 보관하지 않습니다.)

필드 매핑

| EventIn 필드 | 원문(RSS / Atom) | 비고 |
|---|---|---|
| source | 출처 이름(수집기 설정) | 원문 링크는 reporter_note에 |
| (원문 ID) | `guid` → 없으면 `link` / Atom `id` | `feed_items.external_id` |
| event_id | `EXT-<출처 키>-<원문 ID SHA-256 앞 12자>` | 같은 원문 ID → 항상 같은 event_id |
| version | 없음 → 수집기가 매김 | 실질·표기 변경마다 +1, 중복·이전 버전은 그대로 |
| published_at | Atom `updated` → 없으면 `pubDate`/`dc:date`/Atom `published` | 시간대 없으면 +09:00 가정, `feed_items`에 게시·갱신 시각 따로 |
| title / summary / details | `title` / `description`(Atom `summary`) / `content:encoded`(Atom `content`) | HTML 제거·길이 제한 |
| industry · hazard_types · work_type · equipment | 제목+요약+상세+분류(category) 키워드 | 판단 필드(material) |
| status | 제목 해결 휴리스틱 | OPEN / RESOLVED |
| synthetic | 실제 출처(RSS) → false, 오프라인 합성 스냅샷 → true | 데이터 출처 축을 이벤트에 그대로 남긴다 |
| event_type | 항상 `official_notice` | |
| related_issue_id | 없음(null) | 담당자 평가와 자동 연결하지 않음 |

## 9. 자동 검사

```powershell
cd backend
..\.venv\Scripts\python -m pytest -q tests\test_adv_feeds.py
```

네트워크 없이(`httpx.MockTransport`·합성 스냅샷) RSS·Atom 파싱, DOCTYPE/ENTITY 거부, 크기 초과 거부, 정규화 길이·HTML 제거,
기준선(전달 0), 스냅샷 순서별 분류, 실패 시 상태 보존, 재시작 후 재알림 없음, 같은 공지 두 번 → 실행 1회를 확인합니다.
사전 판단(TODO 3-1)을 쓰는 두 검사는 3교시를 마치기 전에는 `TODO`로 표시됩니다.
