# Scope guardrails (v1)

Out-of-scope per `docs/requirements.md`. Do not add without an explicit scope change.

- **No production deployment.** V1 runs on `langgraph dev` only.
- **No parallel subagents in v1.** Sequential execution; batched parallel is v1.1.
- **No Deep Agents v0.5 `AsyncSubAgent` (remote servers).** Out of scope for any version.
- **No web UI.** LangGraph Studio is the UI.
- **No second search provider.** Tavily only.
- **No topic guardrails.** The agent researches whatever the user asks.
- **No benchmark harness** vs ChatGPT / Gemini / Claude. README makes the argument in prose.
- **No refactoring the four-node outer graph** without updating `docs/design.md` first.
- **No bypassing clarify gate, iteration cap, or wall-clock timeout.** Tuning constants is fine.
- **No passing full subagent content back to main agent context.** Filesystem-first invariant.
