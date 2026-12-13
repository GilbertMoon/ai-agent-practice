-- 재인덱싱에서 사라졌지만 과거 실행의 근거(evidence)로 참조되는 청크는 지우지 않고 '은퇴' 표시한다.
-- 은퇴 청크는 검색에서 빠지고, 과거 보고서의 출처 표시에만 쓰인다.
SET search_path = ss01_safetymate, public;
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS retired_at timestamptz;
