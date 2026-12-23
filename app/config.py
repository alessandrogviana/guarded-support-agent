"""Settings from environment variables. Without a model configured, the demo model is used."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    steps_per_message: int = 6
    seconds_per_message: float = 40
    model_calls_per_conversation: int = 40
    cost_per_conversation_usd: float = 0.10


@dataclass(frozen=True)
class ModelSettings:
    base_url: str
    api_key: str
    name: str
    usd_per_million_input: float
    usd_per_million_output: float


def model_settings(prefix: str) -> ModelSettings | None:
    """Read LLM_* or BACKUP_LLM_*. None when that model is not configured."""
    url, name = os.getenv(f"{prefix}_BASE_URL", ""), os.getenv(f"{prefix}_MODEL", "")
    if not (url and name):
        return None
    return ModelSettings(
        base_url=url.rstrip("/"),
        api_key=os.getenv(f"{prefix}_API_KEY", ""),
        name=name,
        usd_per_million_input=float(os.getenv(f"{prefix}_USD_PER_MILLION_INPUT") or 0),
        usd_per_million_output=float(os.getenv(f"{prefix}_USD_PER_MILLION_OUTPUT") or 0),
    )
