import asyncio

import pytest


@pytest.fixture(autouse=True)
def _load_env():
    from dotenv import load_dotenv

    load_dotenv()


def test_graph_compiles():
    from deep_research_agent.graph import build_graph

    graph = asyncio.run(build_graph())
    nodes = list(graph.get_graph().nodes)
    assert "__start__" in nodes
    assert "deep_agent" in nodes
    assert "write_report" in nodes
    assert "__end__" in nodes
