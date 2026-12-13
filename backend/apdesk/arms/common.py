"""Plumbing every arm shares: the metered client, token counting, run folders."""

import os
import re
from functools import cache
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
ROOT = Path(__file__).resolve().parents[3]
DESK = ROOT / "desk"


def meter_client(arm: str, invoice: str, rep: int) -> OpenAI:
    """All arms call through the meter, which holds the Groq key. Stage tags go per call."""
    return OpenAI(base_url=f"http://127.0.0.1:{os.getenv('METER_PORT', 8787)}/v1", api_key="via-meter",
                  default_headers={"X-Arm": arm, "X-Invoice": invoice, "X-Rep": str(rep)}, max_retries=0)


def lc_model(model: str, arm: str, invoice: str, rep: int, stage: str):
    """LangChain chat model on the same metered endpoint and the same pinned settings."""
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(model=model, base_url=f"http://127.0.0.1:{os.getenv('METER_PORT', 8787)}/v1",
                      api_key="via-meter", max_retries=0, reasoning_effort=os.getenv("REASONING_EFFORT", "low"),
                      default_headers={"X-Arm": arm, "X-Invoice": invoice, "X-Rep": str(rep), "X-Stage": stage})


def chat_kwargs(model: str) -> dict:
    """Pinned for every arm: same model, same reasoning effort, no streaming."""
    return {"model": model, "reasoning_effort": os.getenv("REASONING_EFFORT", "low")}


@cache
def _enc():
    import tiktoken
    return tiktoken.get_encoding("o200k_base")  # gpt-oss tokenizer family; an estimate for other models


def count_tokens(text: str) -> int:
    return len(_enc().encode(text))


def strip_fences(text: str) -> str:
    m = re.fullmatch(r"\s*```[a-zA-Z]*\n(.*?)\n?```\s*", text, re.S)
    return (m.group(1) if m else text).strip() + "\n"


def run_dir(arm: str, invoice: str, rep: int) -> Path:
    return ROOT / "runs" / arm / invoice / str(rep)
