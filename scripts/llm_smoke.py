from signaldesk.llm import llm_from_env

llm = llm_from_env()
text = llm.complete("Answer in one short sentence.", "What is TISAX about?", max_tokens=200)
print(llm.name, getattr(llm, "model", "-"))
print(repr(text[:300]))
