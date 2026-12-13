-- 이전 Kit로 만든 DB: 실패 실행까지 막던 옛 고유 색인을 지운다(새 색인은 001에서 만든다).
-- 실패 실행 기록은 지우지 않는다. 데이터 초기화 없이 그대로 적용된다.
SET search_path = ss01_safetymate, public;
DROP INDEX IF EXISTS runs_one_per_event_version;
