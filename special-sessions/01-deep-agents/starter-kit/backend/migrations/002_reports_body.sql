-- 보고서: Agent가 작성한 본문(1~8절)과 서버가 붙이는 출처·승인 상태 절을 분리 보관한다.
SET search_path = ss01_safetymate, public;
ALTER TABLE reports ADD COLUMN IF NOT EXISTS agent_body text;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS gate jsonb;
