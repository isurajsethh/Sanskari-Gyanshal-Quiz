import asyncio
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any, Optional

from quizbot.shared import config

logger = logging.getLogger("quizbot.database.db")

_DB_INSTANCE: Optional["AsyncSQLiteDB"] = None
_DB_LOCK = asyncio.Lock()


class AsyncCursor:
    def __init__(self, cursor: sqlite3.Cursor) -> None:
        self._cursor = cursor

    @property
    def lastrowid(self) -> int | None:
        return self._cursor.lastrowid

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def description(self) -> Any:
        return self._cursor.description

    async def fetchone(self) -> Any:
        return await asyncio.to_thread(self._cursor.fetchone)

    async def fetchall(self) -> list[Any]:
        return await asyncio.to_thread(self._cursor.fetchall)

    async def fetchmany(self, size: int | None = None) -> list[Any]:
        if size is None:
            return await asyncio.to_thread(self._cursor.fetchmany)
        return await asyncio.to_thread(self._cursor.fetchmany, size)

    async def close(self) -> None:
        await asyncio.to_thread(self._cursor.close)

    async def __aenter__(self) -> "AsyncCursor":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()


class AsyncSQLiteDB:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None
        self._io_lock = asyncio.Lock()
        self.row_factory = sqlite3.Row

    async def connect(self) -> "AsyncSQLiteDB":
        async with self._io_lock:
            if self._conn is not None:
                return self
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

            def _open() -> sqlite3.Connection:
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA foreign_keys=ON;")
                return conn

            self._conn = await asyncio.to_thread(_open)
            await self._create_tables_unlocked()
            return self

    async def _create_tables_unlocked(self) -> None:
        assert self._conn is not None

        def _init_schema() -> None:
            cur = self._conn.cursor()
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    is_admin INTEGER DEFAULT 0,
                    is_banned INTEGER DEFAULT 0,
                    score INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS quizzes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    owner_id INTEGER,
                    folder TEXT,
                    questions_json TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS scores (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    quiz_id INTEGER,
                    points INTEGER DEFAULT 0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            self._conn.commit()
            cur.close()

        await asyncio.to_thread(_init_schema)

    async def execute(self, sql: str, parameters: tuple[Any, ...] | list[Any] = ()) -> AsyncCursor:
        async with self._io_lock:
            if self._conn is None:
                await self.connect()
            assert self._conn is not None

            def _exec() -> sqlite3.Cursor:
                cur = self._conn.cursor()
                cur.execute(sql, parameters)
                return cur

            cursor = await asyncio.to_thread(_exec)
            return AsyncCursor(cursor)

    async def executemany(
        self, sql: str, seq_of_parameters: list[tuple[Any, ...]] | list[list[Any]]
    ) -> AsyncCursor:
        async with self._io_lock:
            if self._conn is None:
                await self.connect()
            assert self._conn is not None

            def _execmany() -> sqlite3.Cursor:
                cur = self._conn.cursor()
                cur.executemany(sql, seq_of_parameters)
                return cur

            cursor = await asyncio.to_thread(_execmany)
            return AsyncCursor(cursor)

    async def executescript(self, sql_script: str) -> None:
        async with self._io_lock:
            if self._conn is None:
                await self.connect()
            assert self._conn is not None

            def _execscript() -> None:
                self._conn.executescript(sql_script)

            await asyncio.to_thread(_execscript)

    async def commit(self) -> None:
        async with self._io_lock:
            if self._conn is not None:
                await asyncio.to_thread(self._conn.commit)

    async def rollback(self) -> None:
        async with self._io_lock:
            if self._conn is not None:
                await asyncio.to_thread(self._conn.rollback)

    async def close(self) -> None:
        async with self._io_lock:
            if self._conn is not None:
                conn = self._conn
                self._conn = None
                await asyncio.to_thread(conn.close)


Database = AsyncSQLiteDB


def _resolve_db_path() -> str:
    env_path = os.getenv("DATABASE_PATH") or os.getenv("DB_PATH")
    if env_path:
        return env_path
    cfg_path = getattr(config, "DATABASE_PATH", None) or getattr(config, "DB_PATH", None)
    if cfg_path:
        return str(cfg_path)
    return "/tmp/quizbot.db" if os.path.isdir("/tmp") else "quizbot.db"


async def init_db(db_path: Optional[str] = None) -> AsyncSQLiteDB:
    global _DB_INSTANCE
    async with _DB_LOCK:
        if _DB_INSTANCE is None:
            path = db_path or _resolve_db_path()
            instance = AsyncSQLiteDB(path)
            await instance.connect()
            _DB_INSTANCE = instance
            logger.info("SQLite database initialized at %s", path)
        return _DB_INSTANCE


async def close_db() -> None:
    global _DB_INSTANCE
    async with _DB_LOCK:
        if _DB_INSTANCE is not None:
            await _DB_INSTANCE.close()
            _DB_INSTANCE = None
            logger.info("SQLite database closed.")


def get_db() -> AsyncSQLiteDB:
    if _DB_INSTANCE is None:
        raise RuntimeError("Database not initialized. Call init_db(...) at startup.")
    return _DB_INSTANCE


__all__ = [
    "AsyncCursor",
    "AsyncSQLiteDB",
    "Database",
    "init_db",
    "close_db",
    "get_db",
]