from pathlib import Path

import aiosqlite
from langgraph.graph import END, START, StateGraph
from langgraph.store.sqlite.aio import AsyncSqliteStore

from deep_research_agent.nodes.deep_agent_node import deep_agent_node
from deep_research_agent.nodes.write_report import write_report_node
from deep_research_agent.state import ResearchState

STORE_DB_PATH = Path(__file__).resolve().parents[2] / "langgraph.db"


async def _open_store() -> AsyncSqliteStore:
    conn = await aiosqlite.connect(str(STORE_DB_PATH), isolation_level=None)
    store = AsyncSqliteStore(conn)
    await store.setup()
    return store


async def build_graph():
    store = await _open_store()
    return (
        StateGraph(ResearchState)
        .add_node("deep_agent", deep_agent_node)
        .add_node("write_report", write_report_node)
        .add_edge(START, "deep_agent")
        .add_edge("deep_agent", "write_report")
        .add_edge("write_report", END)
        .compile(store=store)
    )
