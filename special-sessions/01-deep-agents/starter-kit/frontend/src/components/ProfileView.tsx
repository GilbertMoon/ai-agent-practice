import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { fmtTime } from "../labels";
import type { Me } from "../types";
import { ErrorBox, Loading } from "./Badges";

const KEY_KO: Record<string, string> = {
  user_id: "사용자 ID",
  display_name: "이름",
  workplace: "사업장",
  industry: "업종",
  job_role: "직무",
  equipment: "보유 장비",
  interests: "관심 위험",
  notification_preferences: "알림 설정",
  synthetic: "합성 데이터",
  channel: "채널",
  min_decision: "알림 최소 판단",
  auto_process: "자동 처리(Inbox 감시)",
  // 기존 위험성평가 body(jsonb)
  hazards: "위험요인",
  controls: "통제 대책",
  gaps_known: "알려진 공백",
  resolution: "처리 결과",
  last_reviewed: "최종 검토일",
};

const show = (v: unknown): string =>
  Array.isArray(v)
    ? v.join(", ")
    : typeof v === "boolean"
      ? v ? "예" : "아니요"
      : typeof v === "object" && v
        ? Object.entries(v).map(([k, x]) => `${KEY_KO[k] ?? k}: ${show(x)}`).join(" · ")
        : String(v ?? "—");

export function ProfileView({ user }: { user: string }) {
  const [me, setMe] = useState<Me | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let off = false;
    setMe(null);
    setErr(null);
    api.me(user).then((m) => !off && setMe(m), (e) => !off && setErr(errorText(e)));
    return () => {
      off = true;
    };
  }, [user]);
  if (err) return <ErrorBox message={err} />;
  if (!me) return <Loading />;
  return (
    <div className="grid-2">
      <section className="card" aria-label="프로필">
        <h3>프로필 (합성 데이터)</h3>
        <dl className="kv">
          {Object.entries(me.profile).map(([k, v]) => (
            <div key={k} className="kv-row">
              <dt>{KEY_KO[k] ?? k}</dt>
              <dd>{show(v)}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section className="card" aria-label="기존 위험성평가">
        <h3>기존 위험성평가 ({me.assessments.length})</h3>
        <ul className="assessments">
          {me.assessments.map((a) => (
            <li key={a.assessment_id}>
              <strong>{a.title}</strong> <span className={`badge assess-${a.status.toLowerCase()}`}>{a.status}</span>
              <div className="muted small">
                {a.issue_key} · 갱신 {fmtTime(a.updated_at)}
              </div>
              {a.body && typeof a.body === "object" ? (
                <dl className="kv small">
                  {Object.entries(a.body).map(([k, v]) => (
                    <div key={k} className="kv-row">
                      <dt>{KEY_KO[k] ?? k}</dt>
                      <dd>{Array.isArray(v) && v.length === 0 ? "없음" : show(v)}</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="small">{show(a.body)}</p>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
