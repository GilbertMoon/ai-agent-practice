# (선택 실험) 역할별 모델 선택

기본 실습은 **모든 역할이 같은 모델**(`CHAT_MODEL`, 기본 `gpt-6-luna`)을 쓴다. 이 문서는 역할마다 다른 모델을 써 보는 선택 실험이다. 기본 실습 결과와 섞지 말고 따로 기록한다.

## 1. 설정

`.env`에 바꾸고 싶은 역할만 넣는다. 비워 둔 역할은 `CHAT_MODEL`을 쓴다.

| 변수 | 역할 | 하는 일 |
|---|---|---|
| `SS01_COORDINATOR_MODEL` | Coordinator(메인 에이전트) | 계획·위임·판단 제출·보고서 작성 |
| `SS01_RESEARCH_MODEL` | research-analyst | 근거 검색·요약 |
| `SS01_SAFETY_MODEL` | safety-analyst | 위험 분석 |

- `claude-`로 시작하는 모델은 `ANTHROPIC_API_KEY`가 필요하다. 키가 없으면 실행 전에 멈춘다(모델 호출 없음).
- 도구·프롬프트·서버 규칙(인용 검증, ACTION 확정 규칙, 승인)은 모델이 바뀌어도 그대로다.
- 세 변수가 모두 비어 있거나 `CHAT_MODEL`과 같으면 기본 실습과 완전히 같은 경로로 실행된다.

예시(본인 키·비용으로만):

```
SS01_RESEARCH_MODEL=gpt-6.2-sol
SS01_SAFETY_MODEL=claude-sonnet-5-5
ANTHROPIC_API_KEY=<본인-키>
```

## 2. 단가(추정용)

USD / 100만 토큰, 표준 처리 기준. 2026-12-14에 각 공급자 공식 문서(모델 목록·가격 페이지)에서 확인했다. **가격은 바뀐다. 실험 전에 공식 문서에서 다시 확인한다.**

| 모델 | 입력 | 출력 | 비고 |
|---|---|---|---|
| gpt-6-luna | 0.10 | 0.50 | 기본 |
| gpt-6.2-sol | 2 | 10 | |
| gpt-6.3-astra | 8 | 40 | |
| claude-haiku-5-5 | 0.10 | 0.50 | 입력 100K 토큰 초과 프롬프트는 더 높은 단가 |
| claude-sonnet-5-5 | 2 | 10 | |
| claude-opus-5-5 | 4 | 20 | |
| claude-fable-5-2 | 8 | 40 | |
| text-embedding-3-small | 0.02 | — | 임베딩(입력만) |

- 코드의 단가표는 `backend\app\pricing.py`이다. 표에 없는 모델의 비용은 `N/A`로 표시하고 0으로 계산하지 않는다.
- 캐시 할인·배치 할인은 반영하지 않는다(추정값). 실제 청구 금액은 각 공급자 콘솔에서 확인한다.

## 3. 기록

- 실행 기록(`runs.usage`)에 모델별 호출 수·토큰(`by_model`)과 역할별 모델 이름(`role_models`)이 남는다. LangSmith Trace의 metadata에도 같은 값이 붙는다.
- `.\scripts\record.ps1 -Latest -Practice 14` 기록표의 `모델/도구 횟수`, `입력/출력 토큰`, `처리 ms·비용` 칸이 모델별 값과 비용 추정을 함께 적는다.
- 비교할 때는 같은 사건·같은 프로필·같은 색인으로 모델만 바꾼다. 한 번의 실행으로 품질 우열을 단정하지 않는다(같은 설정에서도 결과가 달라질 수 있다).

## 4. 자동 검사

`backend\tests\test_adv_trace_models.py`가 기본값(단일 모델 유지), 역할별 모델 적용, 키 없는 claude 모델 거부, 비용 추정을 오프라인으로 확인한다. 실제 모델 품질 비교는 Live 확인이 필요하다.
