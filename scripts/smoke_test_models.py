"""Smoke test: verify both models produce well-formed tool calls via OpenRouter.

Run: python scripts/smoke_test_models.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from langchain_core.tools import tool

from deep_research_agent.models import (
    MAIN_AGENT_MODEL,
    SUBAGENT_MODEL,
    get_main_model,
    get_subagent_model,
)


@tool
def add(a: float, b: float) -> float:
    """Add two numbers.

    Args:
        a: First number
        b: Second number
    """
    return a + b


def test_tool_calling(model_name: str, model):
    bound = model.bind_tools([add])
    print(f"\n--- Testing {model_name} ---")
    response = bound.invoke("What is 3 + 5?")

    if response.tool_calls:
        tc = response.tool_calls[0]
        print(f"  Tool call: {tc['name']}({tc['args']})")
        assert tc["name"] == "add", f"Expected tool name 'add', got '{tc['name']}'"
        assert "a" in tc["args"] and "b" in tc["args"], f"Missing args: {tc['args']}"
        print(f"  PASS")
        return True
    else:
        print(f"  FAIL: No tool calls in response")
        print(f"  Response content: {response.content[:200]}")
        return False


if __name__ == "__main__":
    print("Model smoke test: tool-calling verification")
    print(f"Main model:     {MAIN_AGENT_MODEL}")
    print(f"Subagent model: {SUBAGENT_MODEL}")

    main_ok = test_tool_calling("main (DeepSeek V3.2)", get_main_model())
    sub_ok = test_tool_calling("subagent (Nemotron free)", get_subagent_model())

    print("\n--- Summary ---")
    print(f"Main model:     {'PASS' if main_ok else 'FAIL'}")
    print(f"Subagent model: {'PASS' if sub_ok else 'FAIL'}")

    if not (main_ok and sub_ok):
        print("\nAt least one model failed tool-calling. See CHANGELOG fallback chain.")
        sys.exit(1)

    print("\nBoth models passed. Ready for Phase 2.")
