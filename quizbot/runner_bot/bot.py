import asyncio
from pyrogram import Client, idle
from quizbot.shared import config


def _get_runner_token() -> str:
    return (
        getattr(config, "RUNNER_BOT_TOKEN", "")
        or getattr(config, "BOT_TOKEN", "")
        or getattr(config, "CREATOR_BOT_TOKEN", "")
        or ""
    ).strip()


def create_runner_client() -> Client:
    token = _get_runner_token()
    return Client(
        name="sanskari_runner_bot",
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        bot_token=token,
        in_memory=True,
    )


async def run_runner_bot() -> None:
    token = _get_runner_token()
    if not token:
        while True:
            await asyncio.sleep(3600)

    app = create_runner_client()
    await app.start()
    try:
        await idle()
    finally:
        if app.is_initialized:
            await app.stop()