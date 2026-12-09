import os
os.environ['LANGSMITH_TRACING'] = 'false'
os.environ['LANGCHAIN_TRACING_V2'] = 'false'
from lesson17_lab import PROMPT
try:
    PROMPT.invoke({})
except KeyError as e:
    print(type(e).__name__, e)
else:
    raise AssertionError("Missing variable was accepted")
