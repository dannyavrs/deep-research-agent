# Skill invocation mapping

Before writing code for any task, invoke the matching `langchain-skills` plugin skill. These pull in current patterns from fast-moving libraries (especially `deepagents`).

| When touching... | Invoke skill |
|---|---|
| `create_deep_agent`, `SubAgent`, middleware assembly | `langchain-skills:deep-agents-core` |
| `FilesystemMiddleware`, `StateBackend`, `StoreBackend`, `CompositeBackend` | `langchain-skills:deep-agents-memory` |
| `SubAgentMiddleware`, `TodoListMiddleware`, subagent specs | `langchain-skills:deep-agents-orchestration` |
| `StateGraph`, nodes, edges, state schemas | `langchain-skills:langgraph-fundamentals` |
| `interrupt()`, human-in-the-loop clarify gate | `langchain-skills:langgraph-human-in-the-loop` |
| `LangGraph Store`, persistence verification | `langchain-skills:langgraph-persistence` |
| Custom middleware hooks (guardrails, call counting) | `langchain-skills:langchain-middleware` |
| `ChatOpenRouter`, model config | `langchain-skills:langchain-fundamentals` |
| New dependencies, version pinning | `langchain-skills:langchain-dependencies` |

The task list in `docs/tasks.md` labels each task with the specific skill to invoke.
