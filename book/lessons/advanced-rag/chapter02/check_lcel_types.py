import os
os.environ['LANGSMITH_TRACING'] = 'false'
os.environ['LANGCHAIN_TRACING_V2'] = 'false'
from lesson17_lab import CHAIN, QUESTIONS
x = CHAIN.invoke({"question": QUESTIONS[0]})
print("type:", type(x).__name__)
print("isinstance(x, str):", isinstance(x, str))
print("str(x):", str(x))
