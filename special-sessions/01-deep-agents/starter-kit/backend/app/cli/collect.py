"""(선택 심화) 외부 안전 공지 수집 CLI: 출처를 읽고 → EventIn으로 바꾸고 → 변경을 감지해 기록한다.

    python -m app.cli.collect --offline --once --snapshot 1            # 합성 스냅샷(기본, 외부 요청 없음)
    python -m app.cli.collect --offline --watch --interval 5 --max-cycles 3
    python -m app.cli.collect --source moel-notice --once              # 실제 외부 요청(공식 RSS, 키 불필요)
    python -m app.cli.collect --offline --once --snapshot 2 --dispatch-user u-construction

- 첫 수집은 기준선(baseline): 지금 목록을 '이미 본 것'으로 기록만 하고 알림·판단을 하지 않는다.
  --include-recent N 이면 기준선 중 최신 N건만 신규로 다룬다.
- 전달(--dispatch-user)은 기본 꺼짐. 켜면 기존 submit_event(사용자별 pre_gate)로 넘긴다.
  --offline이 아니면 실제 LLM이 호출될 수 있다(비용). 데이터 출처(합성/실제)와 모델(대본/실제)은 별개의 선택이다.
마지막 줄: COLLECT: PASS|FAIL — new X, changed Y, duplicate Z, stale W, failures F   (종료 코드 0 / 1)
"""
from __future__ import annotations

import argparse
import sys
import time

from app import db
from app.config import get_settings
from app.feeds.collector import (REAL_SOURCES, CycleResult, build_collector, fixture_snapshot,
                                 fixture_snapshot_count)
from app.feeds.sources import USER_AGENT, safe_url

MIN_REAL_INTERVAL = 60
KIND_KO = {"BASELINE": "기준선", "NEW": "신규", "NON_MATERIAL": "표기 변경", "MATERIAL": "실질 변경",
           "RESOLVED": "해결", "STALE": "이전 버전(무시)", "RETRY": "재전달"}
EXIT_OK, EXIT_FAIL = 0, 1


def _print_cycle(n: int, res: CycleResult, collector, spec, snapshot: int | None) -> None:
    where = f"스냅샷 {fixture_snapshot(snapshot).name}" if snapshot else safe_url(collector.source.url)
    print(f"[수집 {n}회차] 출처 {collector.key} — {collector.label} — {where}")
    if res.error:
        st = collector.state() or {}
        print(f"  수집 실패: {res.error}")
        print(f"  이전 상태·이력은 그대로 둡니다(연속 실패 {st.get('consecutive_failures', '?')}회). 다음 수집에서 다시 시도합니다.")
        return
    c = res.counts
    if res.baseline:
        print(f"  기준선(첫 수집): {c['baseline']}건을 '이미 본 것'으로 기록했습니다. 알림·판단 실행 없음.")
    print(f"  신규 {c['new']}건 · 실질 변경 {c['material']}건 · 해결 {c['resolved']}건 · 표기 변경 {c['non_material']}건(알림 없음)"
          f" · 중복 {c['duplicate']}건 · 이전 버전 {c['stale']}건" + (f" · 변환 실패 {c['invalid']}건" if c["invalid"] else ""))
    for it in res.items:
        if it["kind"] == "BASELINE":
            continue
        v = f"v{it['version']}" if it.get("version") else "-"
        extra = " [미분류-검토 필요]" if it.get("needs_review") else ""
        disp = f"  → 전달: {it['dispatch']}" if it.get("dispatch") else ""
        print(f"    {KIND_KO.get(it['kind'], it['kind']):<10} {it['event_id']:<32} {v:<4}{extra}{disp}")
    if collector.dispatch_user:
        print(f"  전달: {c['dispatched']}건, 전달 오류 {c['dispatch_errors']}건 (사용자 {collector.dispatch_user})")
        if any("[TODO " in str(it.get("dispatch", "")) for it in res.items):
            print("  안내: 전달은 3교시 pre_gate(TODO 3-1)를 구현해야 동작합니다. 수집·기록은 끝났고,"
                  " 전달은 대기(PENDING)로 남아 구현 후 다음 수집 때 다시 시도합니다.")
    elif c["new"] + c["material"] + c["resolved"]:
        print("  전달 안 함(기본). 사용자에게 넘기려면 --dispatch-user <사용자> (예: u-construction)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="fixture", help="fixture(기본, 오프라인) 또는 " + ", ".join(REAL_SOURCES))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--once", action="store_true", help="한 번 수집(기본)")
    g.add_argument("--watch", action="store_true", help="주기적으로 수집(Ctrl+C로 중지)")
    ap.add_argument("--interval", type=int, default=300, help="수집 간격(초). 실제 출처는 최소 60초")
    ap.add_argument("--max-cycles", type=int, default=0, help="--watch 최대 횟수(0 = Ctrl+C까지)")
    ap.add_argument("--snapshot", type=int, default=1, help="fixture 스냅샷 번호(--watch면 회차마다 다음 스냅샷)")
    ap.add_argument("--dispatch-user", default=None, help="신규·실질 변경을 이 사용자에게 전달(기본: 전달 안 함)")
    ap.add_argument("--include-recent", type=int, default=0, help="기준선 중 최신 N건은 신규로 처리")
    ap.add_argument("--offline", action="store_true", help="격리 DB(*_offline)·대본 모델 사용(외부 LLM 호출 없음)")
    a = ap.parse_args(argv)

    real = a.source != "fixture"
    if real and a.source not in REAL_SOURCES:
        print(f"알 수 없는 출처 '{a.source}'. 사용 가능: fixture, {', '.join(REAL_SOURCES)}")
        print("COLLECT: FAIL — new 0, changed 0, duplicate 0, stale 0, failures 1")
        return EXIT_FAIL
    if not real and not (1 <= a.snapshot <= max(1, fixture_snapshot_count())):
        print(f"스냅샷 번호는 1~{fixture_snapshot_count()} 입니다.")
        return EXIT_FAIL
    interval = a.interval
    if a.watch and real and interval < MIN_REAL_INTERVAL:
        print(f"  안내: 실제 출처는 최소 {MIN_REAL_INTERVAL}초 간격으로만 수집합니다({interval}초 → {MIN_REAL_INTERVAL}초).")
        interval = MIN_REAL_INTERVAL
    interval = max(0, interval)

    if a.offline:
        from app.cli.replay import use_offline
        use_offline()
    else:
        try:
            db.migrate()
        except Exception as exc:  # noqa: BLE001 — DB 없음·꺼짐: 비밀 값 없이 안내
            print(f"DB에 연결할 수 없습니다({type(exc).__name__}). .\\scripts\\init-db.ps1 결과와 DB 실행 여부를 확인하세요.")
            print("COLLECT: FAIL — new 0, changed 0, duplicate 0, stale 0, failures 1")
            return EXIT_FAIL
        if a.dispatch_user and not get_settings().live_ready:
            print("전달(--dispatch-user)은 Live 설정(OPENAI_API_KEY 등)이 필요합니다. 키 없이 보려면 --offline 을 쓰세요.")
            print("COLLECT: FAIL — new 0, changed 0, duplicate 0, stale 0, failures 0")
            return EXIT_FAIL
    if real:
        print(f"※ 실제 외부 요청입니다: GET {safe_url(REAL_SOURCES[a.source].url)} (User-Agent {USER_AGENT}, 인증 없음)")
    else:
        print("※ 오프라인 합성 피드입니다(외부 요청 없음, 실제 공지 아님).")
    if a.dispatch_user:
        print(f"※ 전달 켜짐: 신규·실질 변경·해결을 {a.dispatch_user}에게 submit_event로 넘깁니다"
              + ("(대본 모델)." if a.offline else "(Live: 실제 LLM 호출·비용 발생 가능)."))

    totals = CycleResult()
    cycle = 0
    try:
        while True:
            snap = min(a.snapshot + cycle, max(1, fixture_snapshot_count())) if not real else None
            collector, spec = build_collector(a.source, snapshot=snap or 1, dispatch_user=a.dispatch_user,
                                              include_recent=a.include_recent)
            cycle += 1
            res = collector.collect_once()
            _print_cycle(cycle, res, collector, spec, snap)
            for k in totals.counts:
                totals.counts[k] += res.counts[k]
            if not a.watch or (a.max_cycles and cycle >= a.max_cycles):
                break
            print(f"  다음 수집까지 {interval}초 대기(Ctrl+C로 중지). 감지 지연은 최대 이 간격만큼입니다.")
            end = time.monotonic() + interval
            while time.monotonic() < end:
                time.sleep(min(0.5, max(0.0, end - time.monotonic())))
    except KeyboardInterrupt:
        print(f"\n중지(Ctrl+C) — {cycle}회 수집. 상태는 DB에 있으므로 다시 실행하면 이어서 감지합니다.")
    finally:
        if "app.runs" in sys.modules:          # 전달·오프라인 준비로 불러온 경우에만 정리
            sys.modules["app.runs"].shutdown()
    c = totals.counts
    if c["new"] == 0:
        print("  신규 0건" + (" (기준선 기록만)" if c["baseline"] else ""))
    if c["baseline"]:
        print(f"  기준선 기록 {c['baseline']}건(알림 없음)")
    if c["dispatch_errors"]:
        print(f"  전달 오류 {c['dispatch_errors']}건 — feed_items.dispatch_result 확인")
    ok = c["failures"] == 0 and c["dispatch_errors"] == 0
    print(f"COLLECT: {'PASS' if ok else 'FAIL'} — new {c['new']}, changed {totals.changed}, duplicate {c['duplicate']}, "
          f"stale {c['stale']}, failures {c['failures']}")
    return EXIT_OK if ok else EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
