import { useEffect, useRef, useState } from "react";
import { api, streamUrl } from "./api";
import type { RunEvent } from "./types";

export type StreamState = "idle" | "loading" | "connecting" | "open" | "reconnecting" | "paused" | "ended" | "error";

const STREAM_TYPES = [
  "run_queued", "run_started", "plan_updated", "subagent_started", "subagent_completed", "tool_started",
  "tool_completed", "tool_blocked", "evidence_retrieved", "file_created", "file_updated", "report_saved", "decision_made",
  "server_nudge", "approval_required", "approval_decided", "run_resumed", "approval_result", "run_completed",
  "run_failed",
];
const MAX_RETRIES = 8;

/**
 * 실행 이벤트 구독.
 * 1) REST로 지금까지의 이벤트를 받고 2) live=true이면 마지막 seq 이후부터 SSE를 연다.
 * 연결이 끊기면 마지막으로 받은 seq를 after 쿼리로 넘겨 새 EventSource를 연다
 * (새 EventSource라 브라우저의 Last-Event-ID 자동 전송에는 기대지 않는다).
 * seq로 중복을 제거하므로 재연결로 같은 이벤트가 다시 와도 한 번만 표시된다.
 * live=null(실행 상태 미확인)이면 아무것도 하지 않는다. 재연결 한도(MAX_RETRIES)를 넘기면 state="error"가 되고,
 * 화면의 "다시 시도" 버튼이 nonce를 바꿔 처음부터 다시 구독한다.
 */
export function useRunStream(user: string | null, runId: string | null, live: boolean | null,
                             onTerminal?: () => void, nonce = 0) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [state, setState] = useState<StreamState>("idle");
  const [reconnects, setReconnects] = useState(0);
  const lastSeq = useRef(0);
  const seen = useRef(new Set<number>());
  const terminalCb = useRef(onTerminal);
  terminalCb.current = onTerminal;

  // 실행이 바뀌면 초기화
  useEffect(() => {
    setEvents([]);
    seen.current = new Set();
    lastSeq.current = 0;
    setReconnects(0);
    setState(runId ? "loading" : "idle");
  }, [user, runId]);

  // 사용자가 다시 시도하면 이전 재연결 횟수 표시는 지운다(R04 C4-08)
  useEffect(() => {
    if (nonce > 0) setReconnects(0);
  }, [nonce]);

  useEffect(() => {
    // live === null: 실행 상태를 아직 모름. 상태를 받은 뒤 한 번만 조회·구독한다(R01 D-09 초기 이중 조회).
    if (!user || !runId || live === null) return;
    let cancelled = false;
    let es: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let retries = 0;

    const add = (list: RunEvent[]) => {
      const fresh = list.filter((e) => !seen.current.has(e.seq));
      if (!fresh.length) return;
      fresh.forEach((e) => seen.current.add(e.seq));
      lastSeq.current = Math.max(lastSeq.current, ...fresh.map((e) => e.seq));
      setEvents((prev) => [...prev, ...fresh].sort((a, b) => a.seq - b.seq));
    };

    const open = () => {
      if (cancelled) return;
      setState(retries ? "reconnecting" : "connecting");
      es = new EventSource(streamUrl(user, runId, lastSeq.current));
      es.onopen = () => {
        retries = 0;
        setState("open");
      };
      for (const t of STREAM_TYPES) {
        es.addEventListener(t, (m) => {
          try {
            add([JSON.parse((m as MessageEvent).data) as RunEvent]);
          } catch {
            /* 잘못된 데이터는 무시 */
          }
        });
      }
      const finish = (next: StreamState) => () => {
        es?.close();
        setState(next);
        terminalCb.current?.();
      };
      es.addEventListener("stream_end", finish("ended"));
      es.addEventListener("stream_paused", finish("paused"));
      es.onerror = () => {
        es?.close();
        if (cancelled) return;
        if (retries >= MAX_RETRIES) {
          setState("error");
          return;
        }
        retries += 1;
        setReconnects((n) => n + 1);
        setState("reconnecting");
        timer = setTimeout(open, Math.min(500 * 2 ** retries, 8000));
      };
    };

    (async () => {
      try {
        add(await api.runEvents(user, runId, lastSeq.current));
        if (cancelled) return;
        if (live) open();
        else setState("ended");
      } catch {
        if (!cancelled) setState("error");
      }
    })();

    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      es?.close();
    };
  }, [user, runId, live, nonce]);

  return { events, state, reconnects };
}
