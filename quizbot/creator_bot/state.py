"""
Sanskari Gyanshal Quiz — Creator Bot State & Auto-Cleanup Helpers
"""

from __future__ import annotations

import time
from typing import Any, Optional

from quizbot.shared import config


class SessionStore:
    def __init__(self) -> None:
        self._data: dict[int, dict[str, Any]] = {}

    def __contains__(self, uid: int) -> bool:
        return uid in self._data

    def get(self, uid: int, default: Any = None) -> Any:
        return self._data.get(uid, default)

    def __getitem__(self, uid: int) -> dict[str, Any]:
        return self._data[uid]

    def __setitem__(self, uid: int, value: dict[str, Any]) -> None:
        self._data[uid] = value

    def pop(self, uid: int, default: Any = None) -> Any:
        entry = self._data.pop(uid, default)
        if isinstance(entry, dict):
            entry.clear()
        return entry

    def setdefault(self, uid: int, value: dict[str, Any]) -> dict[str, Any]:
        return self._data.setdefault(uid, value)

    def __len__(self) -> int:
        return len(self._data)


quiz_creation = SessionStore()
edit_sessions = SessionStore()
batch_sessions = SessionStore()
search_state = SessionStore()

_quiz_list_cache: dict[int, dict[str, Any]] = {}


def save_quiz_list_cache(uid: int, quizzes: list[dict]) -> None:
    _quiz_list_cache[uid] = {"data": quizzes, "timestamp": time.time()}


def load_quiz_list_cache(uid: int) -> Optional[dict]:
    entry = _quiz_list_cache.get(uid)
    if entry is None:
        return None
    if time.time() - entry["timestamp"] > config.CACHE_EXPIRY:
        _quiz_list_cache.pop(uid, None)
        return None
    return entry


def clear_quiz_list_cache(uid: int) -> None:
    _quiz_list_cache.pop(uid, None)


def clear_creation_material(uid: int) -> None:
    sess = quiz_creation.pop(uid, None)
    if isinstance(sess, dict):
        if isinstance(sess.get("questions"), list):
            sess["questions"].clear()
        sess.clear()


RATE_LIMIT_BUCKETS: dict[str, tuple[int, int]] = {
    "default": config.CREATOR_RATE_LIMIT_DEFAULT,
    "create": config.CREATOR_RATE_LIMIT_CREATE,
    "strict": config.CREATOR_RATE_LIMIT_STRICT,
}


def check_rate_limit(user_id: int, bucket: str = "default") -> Optional[int]:
    if user_id != config.OWNER_ID:
        return -1
    return None


def rate_limit_status_text(user_id: int) -> str:
    return "Owner unlimited access active (rate limits bypassed for owner)."


class BroadcastControl:
    def __init__(self) -> None:
        self.active = False


broadcast = BroadcastControl()
