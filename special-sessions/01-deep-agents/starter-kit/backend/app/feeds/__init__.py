"""(선택 심화) 외부 안전 공지 수집 + 변경 감지.

두 축은 서로 독립이다.
- 데이터 출처: 합성 JSON 재생(data/events, replay) ↔ 실제 외부 수집(이 패키지, RSS/Atom)
- 모델 실행  : 오프라인 대본 모델(fixture) ↔ 실제 API(live)

수집한 공지는 '판단을 시작시키는 이벤트'일 뿐이다. 판단 근거(검색 대상)는 여전히 공개 PDF 7종이며,
수집한 공지 본문은 기본적으로 벡터 DB에 넣지 않는다.

- sources.py   : 출처 어댑터(RssSource·FixtureSource) — fetch() -> list[RawNotice]
- normalize.py : RawNotice -> 기존 EventIn(외부 텍스트는 신뢰하지 않는 입력으로 정리·길이 제한)
- collector.py : 수집 상태(feed_sources·feed_items), 기준선, 변경 감지, (선택) 사용자 전달
"""
from app.feeds.sources import FeedError, FixtureSource, RawNotice, RssSource  # noqa: F401
