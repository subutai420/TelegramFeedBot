"""Application configuration loaded from .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    """Get a required environment variable or raise an error."""
    value = os.getenv(key)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {key}")
    return value


# Telegram
TELEGRAM_BOT_TOKEN: str = _require("TELEGRAM_BOT_TOKEN")
AUTHORIZED_CHAT_ID: int = int(_require("AUTHORIZED_CHAT_ID"))

# Feed
SOURCE_FEED_URL: str = os.getenv("SOURCE_FEED_URL", "")
REFRESH_INTERVAL_HOURS: int = int(os.getenv("REFRESH_INTERVAL_HOURS", "6"))
MAX_BACKUPS: int = int(os.getenv("MAX_BACKUPS", "5"))

# Server
HOST: str = os.getenv("HOST", "0.0.0.0")
PORT: int = int(os.getenv("PORT", "8080"))
BASE_URL: str = os.getenv("BASE_URL", "http://localhost:8080")

# Database
DB_PATH: Path = Path(os.getenv("DB_PATH", "./data/feedbot.db"))

# Paths
OUTPUT_DIR: Path = Path("./output")
BACKUP_DIR: Path = Path("./backups")
OUTPUT_FEED: Path = OUTPUT_DIR / "feed.xml"
