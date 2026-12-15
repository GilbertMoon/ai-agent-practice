"""#295 회귀: 같은 Budget을 공유하는 누적 단계(initial·nudge·policy_reject)를 CLI가 중복 합산하지 않는다."""
import pytest
from app.agents.limits import AgentLimits, Budget, total_usage
from app.cli.record import _sum_phases


def _call(b, i, o, tools=()):
    b.before_model()
    b.add_usage({"input_tokens": i, "output_tokens": o}, "m")
    for t in tools:
        b.charge_tool(t)


@pytest.mark.parametrize("followup", ["nudge", "policy_reject"])
def test_cumulative_phase_counted_once(followup):
    b = Budget(AgentLimits())                          # runs.py와 같이 initial → followup이 Budget 공유
    _call(b, 1000, 100, ["task"]); _call(b, 2000, 200, ["search_safety_documents"])
    usage = {"model": "m", "role_models": {"coordinator": "m"}, "initial": b.summary()}
    _call(b, 3000, 50, ["send_review_request"])
    usage[followup] = b.summary()
    r = Budget(AgentLimits())                          # resume은 새 Budget
    _call(r, 500, 20, ["send_review_request"])
    usage["resume"] = r.summary()
    for tot in (total_usage(usage), _sum_phases(usage)):
        assert (tot["model_calls"], tot["tool_calls"], tot["subagent_calls"], tot["search_calls"]) == (4, 4, 1, 1)
        assert (tot["input_tokens"], tot["output_tokens"], tot["total_tokens"]) == (6500, 370, 6870)
        assert tot["by_model"]["m"] == {"calls": 4, "input_tokens": 6500, "output_tokens": 370}
        assert tot["elapsed_s"] == pytest.approx(usage[followup]["elapsed_s"] + usage["resume"]["elapsed_s"])


def test_live_e01_shape_unchanged():                   # 실제 E01(ss01_student) 행: initial + resume 만
    usage = {"initial": {"model_calls": 21, "tool_calls": 18, "total_tokens": 118497, "elapsed_s": 65.813},
             "resume": {"model_calls": 1, "tool_calls": 1, "total_tokens": 6947, "elapsed_s": 3.532},
             "model": "x", "agent_mode": "live", "role_models": {"coordinator": "x"}}
    tot = total_usage(usage)
    assert (tot["model_calls"], tot["tool_calls"], tot["total_tokens"], round(tot["elapsed_s"], 1)) == (22, 19, 125444, 69.3)
    assert total_usage(None)["total_tokens"] == 0
