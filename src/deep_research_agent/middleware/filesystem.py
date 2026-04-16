from deepagents.backends import CompositeBackend, StateBackend, StoreBackend


def create_filesystem_backend() -> CompositeBackend:
    # /scratch/* → ephemeral (lost at end of run), /knowledge/* → persistent (survives restarts).
    # No third category — see CLAUDE.md architecture invariants.
    return CompositeBackend(
        default=StateBackend(),
        routes={"/knowledge/": StoreBackend()},
    )
