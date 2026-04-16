import os

from dotenv import load_dotenv
from langchain_openrouter import ChatOpenRouter

load_dotenv()

MAIN_AGENT_MODEL = os.getenv("MAIN_AGENT_MODEL", "google/gemini-2.5-flash")
SUBAGENT_MODEL = os.getenv("SUBAGENT_MODEL", "google/gemini-2.5-flash")


def get_main_model() -> ChatOpenRouter:
    return ChatOpenRouter(model=MAIN_AGENT_MODEL)


def get_subagent_model() -> ChatOpenRouter:
    return ChatOpenRouter(model=SUBAGENT_MODEL)
