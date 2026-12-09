import os
os.environ['LANGSMITH_TRACING'] = 'false'
os.environ['LANGCHAIN_TRACING_V2'] = 'false'
from lesson17_lab import Answer, QUESTIONS, direct
from pydantic import ValidationError

cases = {
    "A": {"answer": "8개", "sources": ["FALL-01"], "abstained": False},
    "B": {"answer": "8개", "abstained": "false"},
    "C": {"answer": "99개", "sources": ["FALL-01"], "abstained": False},
}
for name, payload in cases.items():
    try:
        result = Answer.model_validate(payload)
    except ValidationError as e:
        print(name, "SCHEMA_REJECTED")
        for error in e.errors():
            print(error["loc"], error["type"], error["msg"])
        continue
    print(name, "SCHEMA_ACCEPTED")
    print("CONTENT_MATCH:", result.answer == direct(QUESTIONS[0]))
