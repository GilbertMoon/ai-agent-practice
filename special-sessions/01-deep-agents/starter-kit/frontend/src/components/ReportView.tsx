import { useEffect, useState } from "react";
import { ApiError, api, downloadUrl, errorText } from "../api";
import type { Report } from "../types";
import { Empty, ErrorBox, Loading } from "./Badges";
import { Markdown } from "./Markdown";

const VALIDATION_KO: Record<string, string> = {
  PASS: "인용 검증 통과",
  NEEDS_REVIEW: "검토 필요(아래 항목 확인)",
  FAIL: "인용 검증 실패",
};

export function ReportView({ user, runId, refreshKey, decision, hasReport }: {
  user: string; runId: string; refreshKey: number; decision: string | null; hasReport: boolean;
}) {
  const [report, setReport] = useState<Report | null | "none">(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let off = false;
    setErr(null);
    if (!hasReport) {          // 보고서가 없는 실행(SILENT·진행 중)은 요청하지 않는다(불필요한 404 방지)
      setReport("none");
      return;
    }
    api.report(user, runId).then(
      (r) => !off && setReport(r),
      (e) => {
        if (off) return;
        if (e instanceof ApiError && e.status === 404) setReport("none");
        else setErr(errorText(e));
      },
    );
    return () => {
      off = true;
    };
  }, [user, runId, refreshKey, hasReport]);

  if (err) return <ErrorBox message={err} />;
  if (report === null) return <Loading />;
  if (report === "none")
    return (
      <Empty>
        {decision === "SILENT"
          ? "알림 없음(SILENT) 판단이라 보고서를 만들지 않았습니다. 판단 근거는 요약 카드와 타임라인에서 확인하세요."
          : "아직 보고서가 없습니다. 실행이 끝나면 표시됩니다."}
      </Empty>
    );
  const v = report.validation?.status ?? "UNKNOWN";
  return (
    <div>
      <div className="report-bar">
        <span className={`badge validation-${v.toLowerCase()}`}>{VALIDATION_KO[v] ?? v}</span>
        {report.validation?.problems?.length ? (
          <span className="small muted"> {report.validation.problems.join(" · ")}</span>
        ) : null}
        <a className="button secondary" href={downloadUrl(user, runId)} download>
          Markdown 다운로드
        </a>
      </div>
      <Markdown text={report.markdown} />
    </div>
  );
}
