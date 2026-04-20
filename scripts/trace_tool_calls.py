"""Stream tool calls from a single run and print them in order.

Useful when LangSmith is unavailable. Mirrors `scripts/e2e_test_run.py` args.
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
    call_log: list[str] = []
    async for event in graph.astream_events(
        {"query": query},
        config={"configurable": {"thread_id": thread_id}},
        version="v2",
    ):
        if event["event"] == "on_tool_start":
            name = event.get("name", "?")
            data = event.get("data", {})
            inp = data.get("input", {})
            if isinstance(inp, dict):
                path = inp.get("file_path") or inp.get("path") or ""
                desc = inp.get("description", "") or inp.get("query", "") or ""
                detail = path or str(desc)[:120]
            else:
                detail = str(inp)[:120]
            line = f"{name}: {detail}"
            call_log.append(line)
            print(f"  [{len(call_log):2d}] {line}")
    print(f"\nTotal tool calls: {len(call_log)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True)
    parser.add_argument("--thread-id", default="trace-run")
    args = parser.parse_args()
    asyncio.run(main(args.query, args.thread_id))
