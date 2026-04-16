from deepagents.backends import StateBackend, StoreBackend

from deep_research_agent.middleware.filesystem import create_filesystem_backend


def test_scratch_routes_to_ephemeral():
    backend = create_filesystem_backend()
    resolved, _key = backend._get_backend_and_key("/scratch/plan.md")
    assert isinstance(resolved, StateBackend)


def test_scratch_subagent_routes_to_ephemeral():
    backend = create_filesystem_backend()
    resolved, _key = backend._get_backend_and_key("/scratch/subagent-1-raw.md")
    assert isinstance(resolved, StateBackend)


def test_knowledge_reports_routes_to_persistent():
    backend = create_filesystem_backend()
    resolved, _key = backend._get_backend_and_key("/knowledge/reports/report-2025-01-01.md")
    assert isinstance(resolved, StoreBackend)


def test_knowledge_topics_routes_to_persistent():
    backend = create_filesystem_backend()
    resolved, _key = backend._get_backend_and_key("/knowledge/topics/langgraph.md")
    assert isinstance(resolved, StoreBackend)


def test_unrouted_path_uses_default_ephemeral():
    backend = create_filesystem_backend()
    resolved, _key = backend._get_backend_and_key("/random/file.txt")
    assert isinstance(resolved, StateBackend)


def test_root_file_uses_default_ephemeral():
    backend = create_filesystem_backend()
    resolved, _key = backend._get_backend_and_key("/notes.md")
    assert isinstance(resolved, StateBackend)
