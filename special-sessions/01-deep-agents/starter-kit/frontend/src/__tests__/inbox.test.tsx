// 이벤트 수신함: 같은 버전을 다시 받았을 때 기존 실행 상태(완료·승인 대기·실패 등)를 서버 안내 그대로 보여 준다.
// 색인이 비어 있으면(409 INDEX_NOT_READY) 원인과 해결 명령을 보여 준다.
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { EventInbox } from "../components/EventInbox";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const CATALOG = [{ file: "E01_scaffold_fall_v1.json", event_id: "E01", version: 1, title: "비계 추락(합성)",
                   event_type: "accident", industry: "construction", status: "OPEN" }];

function stub(replay: Response) {
  vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve(
    String(url).includes("/events/replay") ? replay
      : new Response(JSON.stringify(CATALOG), { status: 200, headers: { "Content-Type": "application/json" } }))));
}

describe("이벤트 수신함", () => {
  it("기존 실행이 실패 상태면 '처리됨'이 아니라 서버의 실패 안내를 보여 준다", async () => {
    const msg = "이전 실행이 실패(FAILED)한 이벤트 버전입니다. 같은 버전은 자동으로 다시 실행하지 않습니다.";
    stub(new Response(JSON.stringify({ run_id: "r1", created: false, path: "existing", status: "FAILED",
                                       outcome: "EXISTING_FAILED", message: msg }),
                      { status: 202, headers: { "Content-Type": "application/json" } }));
    render(<EventInbox user="u-construction" onSubmitted={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /E01_scaffold_fall_v1.json/ }));
    expect(await screen.findByRole("status")).toHaveTextContent("실패(FAILED)");
    expect(screen.getByRole("status")).not.toHaveTextContent("이미 처리한 같은 버전입니다");
  });

  it("색인 미준비(409)면 원인과 코드를 오류로 보여 준다", async () => {
    stub(new Response(JSON.stringify({ error: { code: "INDEX_NOT_READY",
                                                message: "NO_DOCUMENTS (문서 0 · 청크 0 · 임베딩 0) — 색인된 문서가 0개입니다." } }),
                      { status: 409, headers: { "Content-Type": "application/json" } }));
    render(<EventInbox user="u-construction" onSubmitted={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /E01_scaffold_fall_v1.json/ }));
    expect(await screen.findByText(/INDEX_NOT_READY/)).toBeInTheDocument();
    expect(screen.getByText(/색인된 문서가 0개/)).toBeInTheDocument();
  });
});
