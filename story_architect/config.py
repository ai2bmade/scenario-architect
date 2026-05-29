import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    telegram_bot_token: str
    allowed_telegram_ids: set[int]
    openai_api_key: str | None
    openai_model: str
    database_path: str


def load_config() -> Config:
    load_dotenv()
    allowed_ids = {
        int(value.strip())
        for value in os.getenv("ALLOWED_TELEGRAM_IDS", "").split(",")
        if value.strip()
    }
    return Config(
        telegram_bot_token=_required("TELEGRAM_BOT_TOKEN"),
        allowed_telegram_ids=allowed_ids,
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-5-mini"),
        database_path=os.getenv("DATABASE_PATH", "/app/data/story_architect.sqlite3"),
    )


def _required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value
