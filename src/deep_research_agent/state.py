import operator
from typing import Annotated

from typing_extensions import TypedDict


class ResearchState(TypedDict, total=False):
    query: str
    refined_query: str
    clarifications: list[str]
    messages: Annotated[list, operator.add]
    agent_response: str
    report_path: str
    stopped_reason: str
