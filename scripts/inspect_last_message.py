"""Run one query and print the raw final agent_response (pre-strip) so we can see
what the planner actually emits before write_report touches it.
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
    result = await graph.ainvoke(
        {"query": query},
        config={"configurable": {"thread_id": thread_id}},
    )
    resp = result.get("agent_response", "")
    print(f"agent_response length: {len(resp)} chars")
    print("=" * 50)
    print(resp)
    print("=" * 50)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True)
    parser.add_argument("--thread-id", default="inspect")
    args = parser.parse_args()
    asyncio.run(main(args.query, args.thread_id))
