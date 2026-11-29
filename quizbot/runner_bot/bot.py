import asyncio
import json
import logging
import os
from typing import Any

from pyrogram import Client, filters, idle
from pyrogram.types import Message

from quizbot.database.db import get_db
from quizbot.shared import config

logger = logging.getLogger("quizbot.runner_bot.bot")

ACTIVE_SESSIONS: dict[int, dict[str, Any]] = {}


def _get_runner_credentials() -> tuple[str, int, str]:
    token = getattr(config, "RUNNER_BOT_TOKEN", "") or os.getenv("RUNNER_BOT_TOKEN", "")
    api_id = int(getattr(config, "API_ID", 0) or os.getenv("API_ID", "0") or 0)
    api_hash = getattr(config, "API_HASH", "") or os.getenv("API_HASH", "")
    return token, api_id, api_hash


async def _fetch_latest_quiz() -> dict[str, Any] | None:
    db = get_db()
    async with await db.execute(
        "SELECT id, title, questions_json FROM quizzes ORDER BY id DESC LIMIT 1"
    ) as cur:
        row = await cur.fetchone()
    if not row:
        return None
    try:
        questions = json.loads(row["questions_json"])
    except Exception:
        questions = []
    return {
        "id": row["id"],
        "title": row["title"],
        "questions": questions if isinstance(questions, list) else [],
    }


def create_runner_client() -> Client:
    token, api_id, api_hash = _get_runner_credentials()
    if not token:
        raise RuntimeError("RUNNER_BOT_TOKEN is missing.")
    if not api_id or not api_hash:
        raise RuntimeError("API_ID or API_HASH is missing.")

    workdir = "/tmp/sessions" if os.path.isdir("/tmp") else "sessions"
    os.makedirs(workdir, exist_ok=True)

    app = Client(
        name="sanskari_runner_bot",
        api_id=api_id,
        api_hash=api_hash,
        bot_token=token,
        workdir=workdir,
    )

    @app.on_message(filters.command("start"))
    async def _start_handler(_client: Client, message: Message) -> None:
        await message.reply_text(
            "<b>Sanskari Gyanshal Quiz Runner Bot</b> ready hai!\n\n"
            "Group mein quiz chalane ke liye mujhe Admin banayein aur ye commands use karein:\n"
            "• <code>/pollquiz</code> — Latest saved quiz poll mein shuru karein\n"
            "• <code>/pause</code> — Chal raha quiz pause karein\n"
            "• <code>/stop</code> — Chal raha quiz band karein\n"
            "• <code>/pdf</code> — Quiz / score report status dekhein\n"
            "• <code>/help</code> — Saari commands dekhein"
        )

    @app.on_message(filters.command("help"))
    async def _help_handler(_client: Client, message: Message) -> None:
        await message.reply_text(
            "<b>Runner Bot Commands:</b>\n"
            "• <code>/start</code> — Bot status check\n"
            "• <code>/pollquiz</code> — Quiz ko Telegram Polls mein chalayein\n"
            "• <code>/pause</code> — Quiz pause/resume karein\n"
            "• <code>/stop</code> — Quiz stop karein\n"
            "• <code>/pdf</code> — Report status"
        )

    @app.on_message(filters.command("pollquiz"))
    async def _pollquiz_handler(client: Client, message: Message) -> None:
        chat_id = message.chat.id
        if chat_id in ACTIVE_SESSIONS:
            await message.reply_text("Is chat mein pehle se ek quiz chal raha hai. Rokne ke liye <code>/stop</code> bhejein.")
            return

        quiz = await _fetch_latest_quiz()
        if not quiz or not quiz["questions"]:
            await message.reply_text(
                "Abhi database mein koi ready quiz nahi mila.\n"
                "Pehle Creator Bot se quiz save karein, phir <code>/pollquiz</code> chalayein."
            )
            return

        questions = quiz["questions"]
        ACTIVE_SESSIONS[chat_id] = {"paused": False, "stopped": False}
        await message.reply_text(
            f"<b>Quiz Shuru:</b> {quiz['title']}\n"
            f"<b>Total Questions:</b> {len(questions)}"
        )

        try:
            for idx, q in enumerate(questions, start=1):
                while ACTIVE_SESSIONS.get(chat_id, {}).get("paused"):
                    await asyncio.sleep(1)
                if ACTIVE_SESSIONS.get(chat_id, {}).get("stopped"):
                    await client.send_message(chat_id, "Quiz rok diya gaya hai.")
                    break

                q_text = str(q.get("question") or q.get("text") or f"Question {idx}")[:280]
                options = q.get("options") or []
                clean_opts = [str(opt)[:95] for opt in options if str(opt).strip()][:10]
                if len(clean_opts) < 2:
                    continue

                correct_idx = q.get("correct_option_id", 0)
                if not isinstance(correct_idx, int) or not (0 <= correct_idx < len(clean_opts)):
                    correct_idx = 0

                explanation = str(q.get("explanation") or "")[:190] or None

                await client.send_poll(
                    chat_id=chat_id,
                    question=f"Q{idx}. {q_text}",
                    options=clean_opts,
                    is_anonymous=False,
                    type="quiz",
                    correct_option_id=correct_idx,
                    explanation=explanation,
                )
                await asyncio.sleep(3)
            else:
                await client.send_message(chat_id, "<b>Quiz complete ho gaya!</b>")
        finally:
            ACTIVE_SESSIONS.pop(chat_id, None)

    @app.on_message(filters.command("pause"))
    async def _pause_handler(_client: Client, message: Message) -> None:
        session = ACTIVE_SESSIONS.get(message.chat.id)
        if not session:
            await message.reply_text("Abhi is chat mein koi quiz nahi chal raha.")
            return
        session["paused"] = not session["paused"]
        status = "pause kar diya gaya hai" if session["paused"] else "dobara shuru kar diya gaya hai"
        await message.reply_text(f"Quiz {status}.")

    @app.on_message(filters.command("stop"))
    async def _stop_handler(_client: Client, message: Message) -> None:
        session = ACTIVE_SESSIONS.get(message.chat.id)
        if not session:
            await message.reply_text("Abhi is chat mein koi quiz nahi chal raha.")
            return
        session["stopped"] = True
        session["paused"] = False
        await message.reply_text("Quiz stop kiya ja raha hai...")

    @app.on_message(filters.command("pdf"))
    async def _pdf_handler(_client: Client, message: Message) -> None:
        await message.reply_text("Score / Quiz PDF feature taiyar hai. Quiz complete hone ke baad result yahan dikhega.")

    return app


async def run_runner_bot() -> None:
    app = create_runner_client()
    await app.start()
    me = await app.get_me()
    logger.info("Runner Bot started as @%s", me.username)
    try:
        await idle()
    finally:
        if app.is_initialized:
            await app.stop()


run_bot = run_runner_bot
start_bot = run_runner_bot
main = run_runner_bot