import asyncio
import inspect
import logging
import signal
from typing import Any

from aiohttp import web

from quizbot.database.db import close_db, init_db
from quizbot.shared import config

logger = logging.getLogger("launcher")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)


async def _health_handler(_request: web.Request) -> web.Response:
    return web.Response(text="OK", status=200)


async def _start_web_server(port: int) -> web.AppRunner:
    app = web.Application()
    app.router.add_get("/", _health_handler)
    app.router.add_get("/health", _health_handler)
    app.router.add_head("/", _health_handler)
    app.router.add_head("/health", _health_handler)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=port)
    await site.start()
    logger.info("Health web server listening on 0.0.0.0:%s", port)
    return runner


async def _call_entry(fn: Any) -> None:
    res = fn()
    if inspect.isawaitable(res):
        await res


async def _run_creator_bot() -> None:
    token = getattr(config, "CREATOR_BOT_TOKEN", "") or getattr(config, "BOT_TOKEN", "")
    if not token:
        logger.warning("Creator Bot token not set; skipping Creator Bot.")
        return

    from quizbot.creator_bot import bot as creator_mod

    for fn_name in ("run_creator_bot", "start_creator_bot", "run_bot", "start_bot", "main"):
        fn = getattr(creator_mod, fn_name, None)
        if callable(fn):
            await _call_entry(fn)
            return

    raise RuntimeError("No entry function found in quizbot.creator_bot.bot")


async def _run_runner_bot() -> None:
    token = getattr(config, "RUNNER_BOT_TOKEN", "")
    if not token:
        logger.warning("RUNNER_BOT_TOKEN not set; skipping Runner Bot.")
        return

    from quizbot.runner_bot import bot as runner_mod

    for fn_name in ("run_runner_bot", "start_runner_bot", "run_bot", "start_bot", "main"):
        fn = getattr(runner_mod, fn_name, None)
        if callable(fn):
            await _call_entry(fn)
            return

    raise RuntimeError("No entry function found in quizbot.runner_bot.bot")


async def main() -> None:
    port = int(getattr(config, "PORT", 8000) or 8000)
    web_runner = await _start_web_server(port)
    await init_db()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _handle_stop(*_args: Any) -> None:
        logger.info("Shutdown signal received, stopping bots...")
        stop_event.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, _handle_stop)
        except NotImplementedError:
            pass

    tasks: list[asyncio.Task[Any]] = []
    creator_token = getattr(config, "CREATOR_BOT_TOKEN", "") or getattr(config, "BOT_TOKEN", "")
    runner_token = getattr(config, "RUNNER_BOT_TOKEN", "")

    if creator_token:
        tasks.append(asyncio.create_task(_run_creator_bot(), name="creator_bot"))
    if runner_token:
        tasks.append(asyncio.create_task(_run_runner_bot(), name="runner_bot"))

    if not tasks:
        logger.error("No bot tokens configured. Set BOT_TOKEN or CREATOR_BOT_TOKEN.")
        await close_db()
        await web_runner.cleanup()
        return

    stop_task = asyncio.create_task(stop_event.wait(), name="stop_watcher")
    all_waitables: set[asyncio.Task[Any]] = set(tasks) | {stop_task}
    pending: set[asyncio.Task[Any]] = set()

    try:
        done, pending = await asyncio.wait(
            all_waitables,
            return_when=asyncio.FIRST_COMPLETED,
        )

        for finished in done:
            if finished is stop_task:
                continue
            exc = finished.exception()
            if exc is not None:
                logger.error("A bot task crashed: %s", exc, exc_info=exc)
                raise exc
    finally:
        for t in pending or all_waitables:
            if not t.done():
                t.cancel()
        await asyncio.gather(*(pending or all_waitables), return_exceptions=True)
        await close_db()
        await web_runner.cleanup()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass