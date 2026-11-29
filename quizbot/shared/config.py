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


def _get_float(name: str, default: float = 0.0) -> float:
    val = os.getenv(name, "").strip()
    if not val:
        return default
    try:
        return float(val)
    except ValueError:
        return default


def _get_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name, "").strip().lower()
    if not val:
        return default
    return val in ("1", "true", "yes", "on")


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
MONGODB_DB_NAME: str = os.getenv(
    "MONGODB_DB_NAME",
    os.getenv("DATABASE_NAME", "sanskari_gyanshal_quiz"),
).strip()
DATABASE_NAME: str = MONGODB_DB_NAME
DB_NAME: str = MONGODB_DB_NAME

# Owner, Admins & Limits
OWNER_ID: int = _get_int("OWNER_ID", 0)
ADMINS: list[int] = [
    int(x) for x in _get_list("ADMINS") if x.lstrip("-").isdigit()
]
if OWNER_ID and OWNER_ID not in ADMINS:
    ADMINS.append(OWNER_ID)

CREATOR_RATE_LIMIT_DEFAULT: int = _get_int("CREATOR_RATE_LIMIT_DEFAULT", 10)
CREATOR_RATE_LIMIT_CREATE: int = _get_int(
    "CREATOR_RATE_LIMIT_CREATE", CREATOR_RATE_LIMIT_DEFAULT
)
CREATOR_RATE_LIMIT_EDIT: int = _get_int(
    "CREATOR_RATE_LIMIT_EDIT", CREATOR_RATE_LIMIT_DEFAULT
)
CREATOR_RATE_LIMIT_DELETE: int = _get_int(
    "CREATOR_RATE_LIMIT_DELETE", CREATOR_RATE_LIMIT_DEFAULT
)
CREATOR_RATE_LIMIT_IMPORT: int = _get_int(
    "CREATOR_RATE_LIMIT_IMPORT", CREATOR_RATE_LIMIT_DEFAULT
)
CREATOR_RATE_LIMIT_STRICT: int = _get_int(
    "CREATOR_RATE_LIMIT_STRICT", CREATOR_RATE_LIMIT_DEFAULT
)
RATE_LIMIT_DEFAULT: int = _get_int("RATE_LIMIT_DEFAULT", CREATOR_RATE_LIMIT_DEFAULT)
DEFAULT_QUIZ_INTERVAL: int = _get_int("DEFAULT_QUIZ_INTERVAL", 5)

# Pagination & Display Defaults
LEADERS_PAGE_SIZE: int = _get_int("LEADERS_PAGE_SIZE", 10)
QUESTIONS_PER_PAGE: int = _get_int("QUESTIONS_PER_PAGE", 10)
PAGE_SIZE: int = _get_int("PAGE_SIZE", LEADERS_PAGE_SIZE)
USERS_PAGE_SIZE: int = _get_int("USERS_PAGE_SIZE", LEADERS_PAGE_SIZE)
QUIZZES_PAGE_SIZE: int = _get_int("QUIZZES_PAGE_SIZE", LEADERS_PAGE_SIZE)
BATCHES_PAGE_SIZE: int = _get_int("BATCHES_PAGE_SIZE", LEADERS_PAGE_SIZE)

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
    MONGODB_DB_NAME = MONGODB_DB_NAME
    DATABASE_NAME = DATABASE_NAME
    DB_NAME = DB_NAME
    OWNER_ID = OWNER_ID
    ADMINS = ADMINS
    CREATOR_RATE_LIMIT_DEFAULT = CREATOR_RATE_LIMIT_DEFAULT
    CREATOR_RATE_LIMIT_CREATE = CREATOR_RATE_LIMIT_CREATE
    CREATOR_RATE_LIMIT_EDIT = CREATOR_RATE_LIMIT_EDIT
    CREATOR_RATE_LIMIT_DELETE = CREATOR_RATE_LIMIT_DELETE
    CREATOR_RATE_LIMIT_IMPORT = CREATOR_RATE_LIMIT_IMPORT
    CREATOR_RATE_LIMIT_STRICT = CREATOR_RATE_LIMIT_STRICT
    RATE_LIMIT_DEFAULT = RATE_LIMIT_DEFAULT
    DEFAULT_QUIZ_INTERVAL = DEFAULT_QUIZ_INTERVAL
    LEADERS_PAGE_SIZE = LEADERS_PAGE_SIZE
    QUESTIONS_PER_PAGE = QUESTIONS_PER_PAGE
    PAGE_SIZE = PAGE_SIZE
    USERS_PAGE_SIZE = USERS_PAGE_SIZE
    QUIZZES_PAGE_SIZE = QUIZZES_PAGE_SIZE
    BATCHES_PAGE_SIZE = BATCHES_PAGE_SIZE
    GEMINI_API_KEY = GEMINI_API_KEY
    OPENAI_API_KEY = OPENAI_API_KEY
    LOG_CHANNEL = LOG_CHANNEL
    PORT = PORT

    @staticmethod
    def validate(bot: str = "both") -> list[str]:
        problems: list[str] = []
        mode = (bot or "both").strip().lower()

        if not Config.API_ID:
            problems.append("API_ID missing")
        if not Config.API_HASH:
            problems.append("API_HASH missing")
        if not Config.MONGODB_URI:
            problems.append("MONGODB_URI missing")

        has_creator = bool(Config.CREATOR_BOT_TOKEN or Config.BOT_TOKEN)
        has_runner = bool(Config.RUNNER_BOT_TOKEN or Config.BOT_TOKEN)

        if mode in ("creator", "creator_bot"):
            if not has_creator:
                problems.append("CREATOR_BOT_TOKEN / BOT_TOKEN missing")
        elif mode in ("runner", "runner_bot"):
            if not has_runner:
                problems.append("RUNNER_BOT_TOKEN / BOT_TOKEN missing")
        else:
            if not has_creator and not has_runner:
                problems.append("Bot token missing")

        return problems


config = Config()


def validate(bot: str = "both") -> list[str]:
    return config.validate(bot=bot)