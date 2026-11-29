import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

from quizbot.shared import config

logger = logging.getLogger("quizbot.database.db")

_DB_INSTANCE: Optional["AsyncCollectionDB"] = None
_DB_LOCK = asyncio.Lock()


def _match_filter(doc: dict[str, Any], flt: dict[str, Any] | None) -> bool:
    if not flt:
        return True
    for key, expected in flt.items():
        if key == "$or" and isinstance(expected, list):
            if not any(_match_filter(doc, sub) for sub in expected):
                return False
            continue
        if key == "$and" and isinstance(expected, list):
            if not all(_match_filter(doc, sub) for sub in expected):
                return False
            continue

        actual = doc.get(key)
        if isinstance(expected, dict):
            for op, val in expected.items():
                if op == "$in":
                    if actual not in (val or []):
                        return False
                elif op == "$nin":
                    if actual in (val or []):
                        return False
                elif op == "$ne":
                    if actual == val:
                        return False
                elif op == "$gt":
                    if actual is None or actual <= val:
                        return False
                elif op == "$gte":
                    if actual is None or actual < val:
                        return False
                elif op == "$lt":
                    if actual is None or actual >= val:
                        return False
                elif op == "$lte":
                    if actual is None or actual > val:
                        return False
                elif op == "$exists":
                    exists = key in doc and doc[key] is not None
                    if bool(val) != exists:
                        return False
                elif op == "$regex":
                    pattern = val if isinstance(val, str) else str(val)
                    flags = re.IGNORECASE if expected.get("$options", "").find("i") != -1 else 0
                    if not isinstance(actual, str) or re.search(pattern, actual, flags) is None:
                        return False
        else:
            if actual != expected:
                return False
    return True


def _apply_update(doc: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    has_operator = any(isinstance(k, str) and k.startswith("$") for k in update.keys())
    if not has_operator:
        merged = {k: v for k, v in update.items() if k != "_id"}
        if "_id" in doc:
            merged["_id"] = doc["_id"]
        return merged

    if "$set" in update and isinstance(update["$set"], dict):
        for k, v in update["$set"].items():
            doc[k] = v

    if "$unset" in update and isinstance(update["$unset"], dict):
        for k in update["$unset"].keys():
            doc.pop(k, None)

    if "$inc" in update and isinstance(update["$inc"], dict):
        for k, v in update["$inc"].items():
            curr = doc.get(k, 0)
            if not isinstance(curr, (int, float)):
                curr = 0
            doc[k] = curr + v

    if "$push" in update and isinstance(update["$push"], dict):
        for k, v in update["$push"].items():
            lst = doc.get(k)
            if not isinstance(lst, list):
                lst = []
            lst.append(v)
            doc[k] = lst

    if "$pull" in update and isinstance(update["$pull"], dict):
        for k, v in update["$pull"].items():
            lst = doc.get(k)
            if isinstance(lst, list):
                doc[k] = [item for item in lst if item != v]

    if "$addToSet" in update and isinstance(update["$addToSet"], dict):
        for k, v in update["$addToSet"].items():
            lst = doc.get(k)
            if not isinstance(lst, list):
                lst = []
            if v not in lst:
                lst.append(v)
            doc[k] = lst

    return doc


class AsyncCursorResult:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = list(docs)
        self._index = 0

    def sort(self, key_or_list: Any, direction: int = 1) -> "AsyncCursorResult":
        if isinstance(key_or_list, list):
            for field, dir_val in reversed(key_or_list):
                rev = dir_val == -1
                self._docs.sort(key=lambda d: (d.get(field) is None, d.get(field)), reverse=rev)
        elif isinstance(key_or_list, str):
            rev = direction == -1
            self._docs.sort(key=lambda d: (d.get(key_or_list) is None, d.get(key_or_list)), reverse=rev)
        return self

    def limit(self, count: int) -> "AsyncCursorResult":
        if count >= 0:
            self._docs = self._docs[:count]
        return self

    def skip(self, count: int) -> "AsyncCursorResult":
        if count > 0:
            self._docs = self._docs[count:]
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        if length is None:
            return [dict(d) for d in self._docs]
        return [dict(d) for d in self._docs[:length]]

    def __aiter__(self) -> "AsyncCursorResult":
        self._index = 0
        return self

    async def __anext__(self) -> dict[str, Any]:
        if self._index >= len(self._docs):
            raise StopAsyncIteration
        item = dict(self._docs[self._index])
        self._index += 1
        return item


class AsyncCollection:
    def __init__(self, parent: "AsyncCollectionDB", name: str) -> None:
        self._db = parent
        self.name = name

    async def find_one(self, filter_doc: dict[str, Any] | None = None, *_args: Any, **_kwargs: Any) -> dict[str, Any] | None:
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            for doc in docs:
                if _match_filter(doc, filter_doc):
                    return dict(doc)
            return None

    def find(self, filter_doc: dict[str, Any] | None = None, *_args: Any, **_kwargs: Any) -> AsyncCursorResult:
        docs = self._db._data.setdefault(self.name, [])
        matched = [dict(doc) for doc in docs if _match_filter(doc, filter_doc)]
        return AsyncCursorResult(matched)

    async def insert_one(self, doc: dict[str, Any], *_args: Any, **_kwargs: Any) -> Any:
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            new_doc = dict(doc)
            if "_id" not in new_doc:
                new_doc["_id"] = self._db._next_id(self.name)
            docs.append(new_doc)
            await self._db._save_unlocked()
            return type("InsertOneResult", (), {"inserted_id": new_doc["_id"]})()

    async def insert_many(self, docs_list: list[dict[str, Any]], *_args: Any, **_kwargs: Any) -> Any:
        inserted_ids = []
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            for raw in docs_list:
                new_doc = dict(raw)
                if "_id" not in new_doc:
                    new_doc["_id"] = self._db._next_id(self.name)
                docs.append(new_doc)
                inserted_ids.append(new_doc["_id"])
            await self._db._save_unlocked()
        return type("InsertManyResult", (), {"inserted_ids": inserted_ids})()

    async def update_one(
        self,
        filter_doc: dict[str, Any],
        update_doc: dict[str, Any],
        upsert: bool = False,
        *_args: Any,
        **_kwargs: Any,
    ) -> Any:
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            for idx, doc in enumerate(docs):
                if _match_filter(doc, filter_doc):
                    updated = _apply_update(dict(doc), update_doc)
                    docs[idx] = updated
                    await self._db._save_unlocked()
                    return type(
                        "UpdateResult",
                        (),
                        {"matched_count": 1, "modified_count": 1, "upserted_id": None},
                    )()

            if upsert:
                base = {
                    k: v
                    for k, v in (filter_doc or {}).items()
                    if not (isinstance(k, str) and k.startswith("$")) and not isinstance(v, dict)
                }
                base["_id"] = self._db._next_id(self.name)
                updated = _apply_update(base, update_doc)
                docs.append(updated)
                await self._db._save_unlocked()
                return type(
                    "UpdateResult",
                    (),
                    {"matched_count": 0, "modified_count": 0, "upserted_id": updated["_id"]},
                )()

            return type(
                "UpdateResult",
                (),
                {"matched_count": 0, "modified_count": 0, "upserted_id": None},
            )()

    async def update_many(
        self,
        filter_doc: dict[str, Any],
        update_doc: dict[str, Any],
        *_args: Any,
        **_kwargs: Any,
    ) -> Any:
        modified = 0
        matched = 0
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            for idx, doc in enumerate(docs):
                if _match_filter(doc, filter_doc):
                    matched += 1
                    docs[idx] = _apply_update(dict(doc), update_doc)
                    modified += 1
            if modified:
                await self._db._save_unlocked()
        return type("UpdateResult", (), {"matched_count": matched, "modified_count": modified})()

    async def delete_one(self, filter_doc: dict[str, Any], *_args: Any, **_kwargs: Any) -> Any:
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            for idx, doc in enumerate(docs):
                if _match_filter(doc, filter_doc):
                    docs.pop(idx)
                    await self._db._save_unlocked()
                    return type("DeleteResult", (), {"deleted_count": 1})()
            return type("DeleteResult", (), {"deleted_count": 0})()

    async def delete_many(self, filter_doc: dict[str, Any], *_args: Any, **_kwargs: Any) -> Any:
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            before = len(docs)
            kept = [doc for doc in docs if not _match_filter(doc, filter_doc)]
            deleted = before - len(kept)
            if deleted:
                self._db._data[self.name] = kept
                await self._db._save_unlocked()
            return type("DeleteResult", (), {"deleted_count": deleted})()

    async def count_documents(self, filter_doc: dict[str, Any] | None = None, *_args: Any, **_kwargs: Any) -> int:
        async with self._db._lock:
            docs = self._db._data.setdefault(self.name, [])
            return sum(1 for doc in docs if _match_filter(doc, filter_doc))

    async def create_index(self, *_args: Any, **_kwargs: Any) -> str:
        return "idx_ok"


class AsyncCollectionDB:
    def __init__(self, store_path: str) -> None:
        self.store_path = store_path
        self._lock = asyncio.Lock()
        self._data: dict[str, list[dict[str, Any]]] = {}
        self._counters: dict[str, int] = {}
        self._collections: dict[str, AsyncCollection] = {}

    def _next_id(self, col_name: str) -> int:
        curr = self._counters.get(col_name, 0) + 1
        self._counters[col_name] = curr
        return curr

    async def _load_unlocked(self) -> None:
        path = Path(self.store_path)
        if not path.exists():
            self._data = {}
            self._counters = {}
            return

        def _read() -> dict[str, Any]:
            with path.open("r", encoding="utf-8") as f:
                raw = json.load(f)
            return raw if isinstance(raw, dict) else {}

        payload = await asyncio.to_thread(_read)
        cols = payload.get("collections")
        ctrs = payload.get("counters")
        self._data = cols if isinstance(cols, dict) else {}
        self._counters = ctrs if isinstance(ctrs, dict) else {}

    async def _save_unlocked(self) -> None:
        path = Path(self.store_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "collections": self._data,
            "counters": self._counters,
        }

        def _write() -> None:
            tmp_path = path.with_suffix(".tmp")
            with tmp_path.open("w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, default=str)
            tmp_path.replace(path)

        await asyncio.to_thread(_write)

    async def connect(self) -> "AsyncCollectionDB":
        async with self._lock:
            await self._load_unlocked()
            if not Path(self.store_path).exists():
                await self._save_unlocked()
        return self

    async def close(self) -> None:
        async with self._lock:
            await self._save_unlocked()

    def collection(self, name: str) -> AsyncCollection:
        col = self._collections.get(name)
        if col is None:
            col = AsyncCollection(self, name)
            self._collections[name] = col
        return col

    def __getitem__(self, name: str) -> AsyncCollection:
        return self.collection(name)

    def __getattr__(self, name: str) -> AsyncCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        return self.collection(name)


Database = AsyncCollectionDB


def _resolve_store_path() -> str:
    env_path = os.getenv("DATABASE_PATH") or os.getenv("DB_PATH")
    if env_path:
        if env_path.endswith(".db"):
            return env_path[:-3] + ".json"
        return env_path
    cfg_path = getattr(config, "DATABASE_PATH", None) or getattr(config, "DB_PATH", None)
    if cfg_path:
        s = str(cfg_path)
        return s[:-3] + ".json" if s.endswith(".db") else s
    return "/tmp/quizbot_store.json" if os.path.isdir("/tmp") else "quizbot_store.json"


async def init_db(db_path: Optional[str] = None) -> AsyncCollectionDB:
    global _DB_INSTANCE
    async with _DB_LOCK:
        if _DB_INSTANCE is None:
            path = db_path or _resolve_store_path()
            instance = AsyncCollectionDB(path)
            await instance.connect()
            _DB_INSTANCE = instance
            logger.info("Collection database initialized at %s", path)
        return _DB_INSTANCE


async def close_db() -> None:
    global _DB_INSTANCE
    async with _DB_LOCK:
        if _DB_INSTANCE is not None:
            await _DB_INSTANCE.close()
            _DB_INSTANCE = None
            logger.info("Collection database closed.")


def get_db() -> AsyncCollectionDB:
    if _DB_INSTANCE is None:
        raise RuntimeError("Database not initialized. Call init_db(...) at startup.")
    return _DB_INSTANCE


__all__ = [
    "AsyncCursorResult",
    "AsyncCollection",
    "AsyncCollectionDB",
    "Database",
    "init_db",
    "close_db",
    "get_db",
]