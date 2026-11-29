from typing import Any
from quizbot.shared import config
from . import http


def _get_premium_ids() -> set[int]:
    ids: set[int] = set()
    for attr in ("PREMIUM_USERS", "PREMIUM_USER_IDS", "VIP_USERS", "ADMINS"):
        val = getattr(config, attr, None)
        if isinstance(val, (list, tuple, set)):
            for item in val:
                try:
                    ids.add(int(item))
                except (TypeError, ValueError):
                    pass
    owner_id = getattr(config, "OWNER_ID", 0)
    if owner_id:
        try:
            ids.add(int(owner_id))
        except (TypeError, ValueError):
            pass
    return ids


async def is_premium_user(user_or_id: Any, db: Any = None) -> bool:
    if user_or_id is None:
        return False

    user_id = getattr(user_or_id, "id", user_or_id)
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False

    if uid in _get_premium_ids():
        return True

    if db is not None:
        for attr in ("is_premium_user", "get_user", "users"):
            target = getattr(db, attr, None)
            if callable(target):
                try:
                    res = target(uid)
                    if hasattr(res, "__await__"):
                        res = await res
                    if isinstance(res, bool):
                        return res
                    if isinstance(res, dict):
                        return bool(
                            res.get("is_premium")
                            or res.get("premium")
                            or res.get("is_vip")
                        )
                except Exception:
                    pass
            elif target is not None and hasattr(target, "find_one"):
                try:
                    doc = await target.find_one({"_id": uid}) or await target.find_one(
                        {"user_id": uid}
                    )
                    if isinstance(doc, dict):
                        return bool(
                            doc.get("is_premium")
                            or doc.get("premium")
                            or doc.get("is_vip")
                        )
                except Exception:
                    pass

    return False


__all__ = ["http", "is_premium_user"]