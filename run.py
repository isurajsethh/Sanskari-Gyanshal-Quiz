#!/usr/bin/env python3
"""
Sanskari Gyanshal Quiz — Personal Telegram Quiz Platform
Owner-controlled Creator Bot (Pyrogram/Kurigram) + Runner Bot (python-telegram-bot).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys

from quizbot.database import init_db, close_db
from quizbot.shared import config
from quizbot.shared.utils.http import close_session

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("launcher")

for noisy in ("httpx", "httpcore", "apscheduler", "pymongo"):
    logging.getLogger(noisy).setLevel(logging.WARNING)


async def _run_creator_bot() -> None:
    from quizbot.creator_bot.bot import run_creator_bot

    logger.info("Starting Sanskari Gyanshal Quiz — Creator Bot...")
    await run_creator_bot()


async def _run_runner_bot() -> None:
    from quizbot.runner_bot.bot import run_runner_bot

    logger.info("Starting Sanskari Gyanshal Quiz — Runner Bot...")
    await run_runner_bot()


async def main(only: str | None) -> None:
    problems = config.validate(bot=only or "both")
    if problems:
        for p in problems:
            logger.error("Config problem: %s", p)
        logger.error("Fix the above in your environment variables / .env file before starting.")
        sys.exit(1)

    logger.info("Connecting to MongoDB (db=%s) ...", config.MONGODB_DB_NAME)
    await init_db(config.MONGODB_URI, config.MONGODB_DB_NAME)
    logger.info("Database ready.")

    tasks: list[asyncio.Task] = []
    if only in (None, "creator"):
        tasks.append(asyncio.create_task(_run_creator_bot(), name="creator_bot"))
    if only in (None, "runner"):
        tasks.append(asyncio.create_task(_run_runner_bot(), name="runner_bot"))

    stop_event = asyncio.Event()

    def _handle_signal(*_args):
        logger.info("Shutdown signal received, stopping bots...")
        stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _handle_signal)
        except NotImplementedError:
            pass

    try:
        done, pending = await asyncio.wait(
            [*tasks, asyncio.ensure_future(stop_event.wait())],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for t in done:
            if t.exception():
                logger.exception("A bot task crashed:", exc_info=t.exception())
    finally:
        logger.info("Shutting down...")
        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await close_session()
        await close_db()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Sanskari Gyanshal Quiz platform.")
    parser.add_argument(
        "--only", choices=["creator", "runner"], default=None,
        help="Run only one bot component (default: run both bots).",
    )
    args = parser.parse_args()

    try:
        asyncio.run(main(args.only))
    except KeyboardInterrupt:
        pass
