from langchain_tavily import TavilySearch


def get_tavily_search() -> TavilySearch:
    return TavilySearch(max_results=3)
