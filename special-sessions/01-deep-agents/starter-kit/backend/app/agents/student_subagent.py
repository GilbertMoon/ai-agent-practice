"""S4-6 개인 Subagent 실습용 설정 파일.

학생은 아래 네 항목(name, description, system_prompt, tool_names)을 직접 바꾼다.
Tool 구현과 실행 제한은 Starter Kit의 mission.py가 제공한다.
"""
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
