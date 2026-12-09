def make_llm(mode: str, api_key: str | None = None):
    if mode == "claude":
        from llm.claude_llm import ClaudeLLM
        return ClaudeLLM(api_key)
    from llm.mock_llm import MockLLM
    return MockLLM()
