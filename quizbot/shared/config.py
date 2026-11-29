import os
from dotenv import load_dotenv

load_dotenv()


def _get_int(name: str, default: int = 0) -> int:
    val = os.getenv(name, "").strip()
    if not val:
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _get_list(name: str) -> list[str]:
    raw = os.getenv(name, "")
    return [item.strip() for item in raw.replace("\n", ",").split(",") if item.strip()]


API_ID: int = _get_int("API_ID", 0)
API_HASH: str = os.getenv("API_HASH", "").strip()

# Bot tokens (single ya comma-separated multiple tokens support)
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
CREATOR_BOT_TOKEN: str = os.getenv("CREATOR_BOT_TOKEN", BOT_TOKEN).strip()
RUNNER_BOT_TOKEN: str = os.getenv("RUNNER_BOT_TOKEN", "").strip()
BOT_TOKENS: list[str] = _get_list("BOT_TOKENS") or [
    t for t in [CREATOR_BOT_TOKEN, RUNNER_BOT_TOKEN, BOT_TOKEN] if t
]

# MongoDB
MONGODB_URI: str = os.getenv("MONGODB_URI", "").strip()
MONGO_URI: str = MONGODB_URI
DATABASE_NAME: str = os.getenv("DATABASE_NAME", "sanskari_gyanshal_quiz").strip()
DB_NAME: str = DATABASE_NAME

# Owner & Admins
OWNER_ID: int = _get_int("OWNER_ID", 0)
ADMINS: list[int] = [
    int(x) for x in _get_list("ADMINS") if x.lstrip("-").isdigit()
]
if OWNER_ID and OWNER_ID not in ADMINS:
    ADMINS.append(OWNER_ID)

# Optional extras
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "").strip()
LOG_CHANNEL: int = _get_int("LOG_CHANNEL", 0)
PORT: int = _get_int("PORT", 8000)


class Config:
    API_ID = API_ID
    API_HASH = API_HASH
    BOT_TOKEN = BOT_TOKEN
    CREATOR_BOT_TOKEN = CREATOR_BOT_TOKEN
    RUNNER_BOT_TOKEN = RUNNER_BOT_TOKEN
    BOT_TOKENS = BOT_TOKENS
    MONGODB_URI = MONGODB_URI
    MONGO_URI = MONGO_URI
    DATABASE_NAME = DATABASE_NAME
    DB_NAME = DB_NAME
    OWNER_ID = OWNER_ID
    ADMINS = ADMINS
    GEMINI_API_KEY = GEMINI_API_KEY
    OPENAI_API_KEY = OPENAI_API_KEY
    LOG_CHANNEL = LOG_CHANNEL
    PORT = PORT


config = Config()
