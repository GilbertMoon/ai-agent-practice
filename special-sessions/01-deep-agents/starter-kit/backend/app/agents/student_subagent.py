"""2교시 S2-3/S2-4, 4교시 S4-6에서 학생이 직접 채우는 Subagent 설정 1개.

STUDENT_SUBAGENT의 name·description·system_prompt·tool_names만 바꾼다(코드 작성 없음).
app.cli.mission이 이 dict를 읽어 Coordinator가 task로 위임할 수 있는 Subagent로 연결한다.
tool_names에는 Starter Kit이 제공하는 읽기 전용 Tool 이름만 쓴다(기본: search_safety_documents, get_existing_assessment).
"""
from __future__ import annotations

STUDENT_SUBAGENT = {
    "name": "student-specialist",
    "description": (
        "산업안전 기준과 현장 점검 기록을 비교하는 목표에서 "
        "특정 위험요인과 관련 근거를 집중 조사해야 할 때 호출한다."
    ),
    "system_prompt": """
너는 학생이 직접 설계한 전문 Subagent다.
- Coordinator가 맡긴 한 가지 하위 업무에만 집중한다.
- 필요한 경우 제공된 검색 Tool로 실제 근거를 찾는다.
- 출처 ID와 페이지가 확인된 내용만 사실로 보고한다.
- 결과를 /student_specialist.md 파일에 저장한다.
- 정보가 없거나 근거가 부족하면 추측하지 말고 확인 불가로 보고한다.
""",
    "tool_names": ["search_safety_documents"],
}
