// RC 시연 점검에서 발견: 기존 위험성평가 body(jsonb 객체)를 React 자식으로 그려 프로필 화면 전체가 빈 화면이 됐다.
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProfileView } from "../components/ProfileView";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const ME = {
  profile: { user_id: "u-construction", display_name: "건설현장 안전관리자 (합성)", industry: "construction",
             equipment: ["시스템 비계"], synthetic: true },
  assessments: [
    { assessment_id: "A1", issue_key: "scaffold_fall", title: "비계 작업 위험성평가", status: "CURRENT",
      body: { hazards: ["작업발판 단부 추락"], controls: ["상부·중간 난간대 설치"], gaps_known: [], last_reviewed: "2026-03-15" },
      updated_at: "2026-12-12T01:00:00Z" },
    { assessment_id: "A2", issue_key: "deck", title: "데크플레이트", status: "RESOLVED",
      body: { hazards: ["데크플레이트 처짐"], resolution: { action: "보강 동바리", done: true } },
      updated_at: "2026-12-12T01:00:00Z" },
  ],
};

describe("프로필 화면", () => {
  it("기존 위험성평가 body(객체)를 항목별로 표시하고 화면이 깨지지 않는다", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(new Response(JSON.stringify(ME), {
      status: 200, headers: { "Content-Type": "application/json" } }))));
    render(<ProfileView user="u-construction" />);
    expect(await screen.findByText("비계 작업 위험성평가")).toBeInTheDocument();
    expect(screen.getByText("작업발판 단부 추락")).toBeInTheDocument();
    expect(screen.getByText("상부·중간 난간대 설치")).toBeInTheDocument();
    expect(screen.getAllByText("위험요인")).toHaveLength(2);
    expect(screen.getByText("없음")).toBeInTheDocument();            // 빈 목록(gaps_known)
    expect(screen.getByText(/보강 동바리/)).toBeInTheDocument();      // 중첩 객체(resolution)
    expect(screen.getByText("시스템 비계")).toBeInTheDocument();
  });
});
