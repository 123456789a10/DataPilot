"""Environment-backed application settings."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"


@dataclass(frozen=True)
class Settings:
    api_key: str = field(default="", repr=False)
    model: str = "qwen-plus"
    base_url: str = DEFAULT_URL
    backend: str = "ms_agent"
    temperature: float = 0.2
    rounds: int = 6
    top_k: int = 5
    timeout: float = 15

    @classmethod
    def load(cls):
        load_dotenv(ROOT / ".env")
        settings = cls(
            api_key=os.getenv("DASHSCOPE_API_KEY", "").strip(),
            model=os.getenv("MODEL_NAME", "qwen-plus").strip(),
            base_url=os.getenv("DASHSCOPE_BASE_URL", DEFAULT_URL).strip(),
            backend=os.getenv("AGENT_BACKEND", "ms_agent").strip(),
            temperature=float(os.getenv("TEMPERATURE", "0.2")),
            rounds=int(os.getenv("MAX_TOOL_ROUNDS", "6")),
            top_k=int(os.getenv("TOP_K", "5")),
            timeout=float(os.getenv("MODEL_TIMEOUT_SECONDS", "15")),
        )
        if settings.backend != "ms_agent":
            raise ValueError("AGENT_BACKEND 必须为 ms_agent")
        if not 0 <= settings.temperature <= 2 or not 2 <= settings.rounds <= 8:
            raise ValueError("TEMPERATURE 须在 0–2 之间，MAX_TOOL_ROUNDS 须在 2–8 之间")
        if not 2 <= settings.top_k <= 12 or not 1 <= settings.timeout <= 60:
            raise ValueError("TOP_K 须在 2–12 之间，MODEL_TIMEOUT_SECONDS 须在 1–60 之间")
        return settings
