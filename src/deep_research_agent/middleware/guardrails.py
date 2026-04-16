import os

from langchain.agents.middleware import wrap_tool_call

MAX_SUBAGENT_CALLS = int(os.getenv("MAX_SUBAGENT_CALLS", "10"))

CAP_HIT_MESSAGE = (
    "You have reached the maximum number of subagent calls ({cap}). "
    "Stop delegating and synthesize your findings NOW using the material "
    "already gathered in /scratch/. Write your final response immediately."
)


def create_iteration_cap_middleware():
    call_count = 0

    @wrap_tool_call
    async def iteration_cap(request, handler):
        nonlocal call_count
        if request.tool_call["name"] != "task":
            return await handler(request)

        call_count += 1
        if call_count > MAX_SUBAGENT_CALLS:
            return CAP_HIT_MESSAGE.format(cap=MAX_SUBAGENT_CALLS)

        return await handler(request)

    return iteration_cap, lambda: call_count
