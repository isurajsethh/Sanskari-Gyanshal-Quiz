import asyncio
import inspect
import logging
import signal
from typing import Any

from aiohttp import web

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


async def _call_maybe_async(fn: Any, *args: Any, **kwargs: Any) -> Any:
    if not callable(fn):
        return None
    try:
        sig = inspect.signature(fn)
        params = list(sig.parameters.values())
        accepts_var_args = any(
            p.kind == inspect.Parameter.VAR_POSITIONAL for p in params
        )
        positional_params = [
            p
            for p in params
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
            and p.default is inspect.Parameter.empty
        ]
        if not accepts_var_args and len(positional_params) > len(args):
            res = fn()
        else:
            res = fn(*args, **kwargs)
    except (TypeError, ValueError):
        res = fn()

    if inspect.isawaitable(res):
        return await res
    return res


def _get_db_module() -> Any:
    try:
        import quizbot.database.db as db_mod
        return db_mod
    except Exception:
        return None


async def _init_database() -> Any:
    db_mod = _get_db_module()
    if db_mod is None:
        logger.warning("quizbot.database.db module not found.")
        return None

    for fn_name in ("init_db", "connect_db", "connect", "setup_db", "init"):
        fn = getattr(db_mod, fn_name, None)
        if callable(fn):
            try:
                result = await _call_maybe_async(fn)
                if result is not None:
                    for attr_name in ("_db", "db", "_database", "database", "_client", "client"):
                        if hasattr(db_mod, attr_name) and getattr(db_mod, attr_name) is None:
                            try:
                                setattr(db_mod, attr_name, result)
                            except Exception:
                                pass
                logger.info("Database initialized via quizbot.database.db.%s", fn_name)
                return db_mod
            except Exception as exc:
                logger.error(
                    "Failed calling quizbot.database.db.%s: %s",
                    fn_name,
                    exc,
                    exc_info=exc,
                )

    logger.warning("No callable init_db found in quizbot.database.db")
    return db_mod


async def _close_database(db_mod: Any) -> None:
    if db_mod is None:
        db_mod = _get_db_module()
    if db_mod is None:
        return

    for fn_name in ("close_db", "disconnect", "close"):
        fn = getattr(db_mod, fn_name, None)
        if callable(fn):
            try:
                await _call_maybe_async(fn)
                logger.info("Database connection closed")
                return
            except Exception:
                pass


async def _run_creator_bot() -> None:
    token = getattr(config, "CREATOR_BOT_TOKEN", "") or getattr(config, "BOT_TOKEN", "")
    if not token:
        logger.warning("Creator Bot token not set; skipping Creator Bot.")
        return

    from quizbot.creator_bot import bot as creator_mod

    for fn_name in ("run_creator_bot", "start_creator_bot", "run_bot", "start_bot", "main"):
        fn = getattr(creator_mod, fn_name, None)
        if callable(fn):
            await _call_maybe_async(fn)
            return

    raise RuntimeError("No entry function found in quizbot.creator_bot.bot")


async def _run_runner_bot() -> None:
    token = getattr(config, "RUNNER_BOT_TOKEN", "")
    if not token:
        logger.info("RUNNER_BOT_TOKEN not set; skipping Runner Bot.")
        return

    from quizbot.runner_bot import bot as runner_mod

    for fn_name in ("run_runner_bot", "start_runner_bot", "run_bot", "start_bot", "main"):
        fn = getattr(runner_mod, fn_name, None)
        if callable(fn):
            await _call_maybe_async(fn)
            return

    raise RuntimeError("No entry function found in quizbot.runner_bot.bot")


async def main() -> None:
    port = int(getattr(config, "PORT", 8000) or 8000)
    web_runner = await _start_web_server(port)
    db_mod = await _init_database()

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
        await web_runner.cleanup()
        await _close_database(db_mod)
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
        await _close_database(db_mod)
        await web_runner.cleanup()
        logger.info("Shutdown complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass