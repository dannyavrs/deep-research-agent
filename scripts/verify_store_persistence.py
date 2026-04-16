"""One-off Task 1.3 verification — put/get round-trip across langgraph dev restart.

Usage:
    uv run python scripts/verify_store_persistence.py put
    # kill langgraph dev, restart it
    uv run python scripts/verify_store_persistence.py get

The `put` run writes a value to the same AsyncSqliteStore that build_graph() uses.
The `get` run, after a server restart, must read the same value back.
If it does, persistence is confirmed and this script can be deleted.
"""

import asyncio
import sys

from deep_research_agent.graph import _open_store

NAMESPACE = ("deep-research-agent", "knowledge")
KEY = "test-persistence"
VALUE = {"value": "hello from session A"}


async def put() -> None:
    store = await _open_store()
    await store.aput(NAMESPACE, KEY, VALUE)
    print(f"put: {NAMESPACE} / {KEY} = {VALUE}")


async def get() -> None:
    store = await _open_store()
    item = await store.aget(NAMESPACE, KEY)
    if item is None:
        print(f"get: MISS — {NAMESPACE} / {KEY} not found")
        sys.exit(1)
    print(f"get: HIT — {NAMESPACE} / {KEY} = {item.value}")
    assert item.value == VALUE, f"value mismatch: expected {VALUE}, got {item.value}"
    print("PASS — value round-tripped across sessions")


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in {"put", "get"}:
        print("usage: verify_store_persistence.py {put|get}", file=sys.stderr)
        sys.exit(2)
    asyncio.run({"put": put, "get": get}[sys.argv[1]]())


if __name__ == "__main__":
    main()
