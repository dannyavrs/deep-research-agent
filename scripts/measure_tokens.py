"""Stream a single run and count tokens, split by planner vs subagent.

Uses `tags` on chat_model events to route usage. Planner events live in the
outer agent's scope; subagent events fire inside `task` tool runs (parent
run_name starts with "researcher" or similar).
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dotenv import load_dotenv

load_dotenv()

from deep_research_agent.graph import build_graph


async def main(query: str, thread_id: str) -> None:
    graph = await build_graph()

    totals = {
        "planner": {"input": 0, "output": 0, "calls": 0},
        "subagent": {"input": 0, "output": 0, "calls": 0},
        "other": {"input": 0, "output": 0, "calls": 0},
    }

    inside_subagent = 0  # depth counter: >0 means we're inside a task tool

    async for event in graph.astream_events(
        {"query": query},
        config={"configurable": {"thread_id": thread_id}},
        version="v2",
    ):
        ev = event["event"]
        name = event.get("name", "") or ""

        if ev == "on_tool_start" and name == "task":
            inside_subagent += 1
        elif ev == "on_tool_end" and name == "task":
            inside_subagent = max(0, inside_subagent - 1)

        if ev == "on_chat_model_end":
            data = event.get("data", {}) or {}
            output = data.get("output")
            usage = None
            if output is not None:
                usage = getattr(output, "usage_metadata", None)
                if usage is None and hasattr(output, "response_metadata"):
                    usage = (output.response_metadata or {}).get("usage_metadata")
            if not usage:
                continue

            in_tokens = usage.get("input_tokens", 0)
            out_tokens = usage.get("output_tokens", 0)

            bucket = "subagent" if inside_subagent > 0 else "planner"
            totals[bucket]["input"] += in_tokens
            totals[bucket]["output"] += out_tokens
            totals[bucket]["calls"] += 1

    print("\n===== Token usage =====")
    for bucket, v in totals.items():
        if v["calls"] == 0 and bucket == "other":
            continue
        total = v["input"] + v["output"]
        print(
            f"{bucket:10s}: {v['calls']:2d} calls | "
            f"in={v['input']:>7,}  out={v['output']:>6,}  total={total:>7,}"
        )
    grand = sum(v["input"] + v["output"] for v in totals.values())
    grand_calls = sum(v["calls"] for v in totals.values())
    print(f"{'TOTAL':10s}: {grand_calls:2d} calls | tokens={grand:,}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True)
    parser.add_argument("--thread-id", default="token-measure")
    args = parser.parse_args()
    asyncio.run(main(args.query, args.thread_id))
