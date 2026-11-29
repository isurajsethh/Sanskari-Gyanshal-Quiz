"""
Sanskari Gyanshal Quiz — Database Package
"""

from .db import Database, get_db, init_db, close_db
from .repositories import (
    UserRepository,
    QuizRepository,
    AuthChatRepository,
    PaymentRepository,
    AIKeyRepository,
    AttemptRepository,
    LeaderboardRepository,
    QuestionStatsRepository,
    MistakeRepository,
    CreatorSettingsRepository,
    ChatSettingsRepository,
    QuizPrefsRepository,
    BatchRepository,
)

__all__ = [
    "Database",
    "get_db",
    "init_db",
    "close_db",
    "UserRepository",
    "QuizRepository",
    "AuthChatRepository",
    "PaymentRepository",
    "AIKeyRepository",
    "AttemptRepository",
    "LeaderboardRepository",
    "QuestionStatsRepository",
    "MistakeRepository",
    "CreatorSettingsRepository",
    "ChatSettingsRepository",
    "QuizPrefsRepository",
    "BatchRepository",
]
