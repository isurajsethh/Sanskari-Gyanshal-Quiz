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


def _extract_user_id(user_or_id: Any) -> int | None:
    if user_or_id is None:
        return None
    user_id = getattr(user_or_id, "id", user_or_id)
    try:
        return int(user_id)
    except (TypeError, ValueError):
        return None


async def is_premium_user(user_or_id: Any, db: Any = None) -> bool:
    uid = _extract_user_id(user_or_id)
    if uid is None:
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


async def revoke_premium(user_or_id: Any, db: Any = None) -> bool:
    uid = _extract_user_id(user_or_id)
    if uid is None:
        return False

    for attr in ("PREMIUM_USERS", "PREMIUM_USER_IDS", "VIP_USERS"):
        val = getattr(config, attr, None)
        if isinstance(val, (list, set)):
            try:
                val.remove(uid)
            except ValueError:
                pass

    if db is not None:
        for method_name in ("revoke_premium", "remove_premium", "unset_premium"):
            fn = getattr(db, method_name, None)
            if callable(fn):
                try:
                    res = fn(uid)
                    if hasattr(res, "__await__"):
                        await res
                    return True
                except Exception:
                    pass

        for attr in ("set_user", "update_user", "users"):
            target = getattr(db, attr, None)
            if callable(target):
                try:
                    res = target(uid, {"is_premium": False, "premium": False})
                    if hasattr(res, "__await__"):
                        await res
                    return True
                except Exception:
                    pass
            elif target is not None and hasattr(target, "update_one"):
                try:
                    await target.update_one(
                        {"$or": [{"_id": uid}, {"user_id": uid}]},
                        {"$set": {"is_premium": False, "premium": False}},
                    )
                    return True
                except Exception:
                    pass

    return True


async def grant_premium(user_or_id: Any, db: Any = None, days: int | None = None) -> bool:
    uid = _extract_user_id(user_or_id)
    if uid is None:
        return False

    for attr in ("PREMIUM_USERS", "PREMIUM_USER_IDS"):
        val = getattr(config, attr, None)
        if isinstance(val, list) and uid not in val:
            val.append(uid)
        elif isinstance(val, set):
            val.add(uid)

    if db is not None:
        for method_name in ("grant_premium", "add_premium", "set_premium"):
            fn = getattr(db, method_name, None)
            if callable(fn):
                try:
                    res = fn(uid, days) if days is not None else fn(uid)
                    if hasattr(res, "__await__"):
                        await res
                    return True
                except TypeError:
                    try:
                        res = fn(uid)
                        if hasattr(res, "__await__"):
                            await res
                        return True
                    except Exception:
                        pass
                except Exception:
                    pass

        users = getattr(db, "users", None)
        if users is not None and hasattr(users, "update_one"):
            try:
                payload: dict[str, Any] = {"is_premium": True, "premium": True}
                if days is not None:
                    payload["premium_days"] = days
                await users.update_one(
                    {"$or": [{"_id": uid}, {"user_id": uid}]},
                    {"$set": payload},
                    upsert=True,
                )
                return True
            except Exception:
                pass

    return True


__all__ = ["http", "is_premium_user", "revoke_premium", "grant_premium"]