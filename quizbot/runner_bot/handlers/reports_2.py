"""
Sanskari Gyanshal Quiz — Chat Report Toggles & Analysis Reports (Owner Only)
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from quizbot.database import AttemptRepository, ChatSettingsRepository, QuizRepository, get_db
from quizbot.shared import config
from quizbot.shared.html.quiz_report import render_analysis_html

from ..telegram_utils import safe_send_message

logger = logging.getLogger(__name__)


def _is_owner(user_id: int | None) -> bool:
    return user_id is not None and user_id == config.OWNER_ID


async def html_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.message.chat_id
    try:
        user_id = update.message.from_user.id if update.message.from_user else None
        if not _is_owner(user_id):
            return

        repo = ChatSettingsRepository(get_db())
        enabled = await repo.toggle(chat_id, "html")
        text = "✅ HTML Reports ENABLED.\nUse /html again to disable." if enabled else "❌ HTML Reports DISABLED.\nUse /html again to enable."
        await safe_send_message(ctx, chat_id, text, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error("html_command error: %s", e)


async def pdf_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.message.chat_id
    try:
        user_id = update.message.from_user.id if update.message.from_user else None
        if not _is_owner(user_id):
            return

        repo = ChatSettingsRepository(get_db())
        enabled = await repo.toggle(chat_id, "pdf")
        text = "✅ PDF Reports ENABLED.\nUse /pdf again to disable." if enabled else "❌ PDF Reports DISABLED.\nUse /pdf again to enable."
        await safe_send_message(ctx, chat_id, text, parse_mode=ParseMode.HTML)
    except Exception as e:
        logger.error("pdf_command error: %s", e)


async def compare_results(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        query = update.callback_query
        user_id = query.from_user.id if query.from_user else None
        if not _is_owner(user_id):
            await query.answer("🚫 Owner only", show_alert=True)
            return

        parts = query.data.split("_")
        qid = parts[1]

        chat_settings_repo = ChatSettingsRepository(get_db())
        settings = await chat_settings_repo.get(int(parts[2])) if len(parts) > 2 else None
        if settings is not None and not settings["html_enabled"]:
            await query.answer(text="❌ HTML reports disabled. Use /html", show_alert=True)
            return

        await query.answer(text="\U0001F4CA Generating analysis...", show_alert=True)

        quiz_repo = QuizRepository(get_db())
        quiz = await quiz_repo.get(qid)
        if not quiz:
            await safe_send_message(ctx, user_id, "❌ Quiz data not found.")
            return

        attempt_repo = AttemptRepository(get_db())
        results = await attempt_repo.list_completed(qid)
        if not results:
            await safe_send_message(ctx, user_id, "No completed attempts found for this quiz yet.")
            return

        html_bytes, filename = await render_analysis_html({**quiz, "qid": qid}, results)
        await ctx.bot.send_document(
            chat_id=user_id, document=html_bytes, filename=filename, caption="\U0001F4CA Your quiz analysis report"
        )
        del html_bytes
    except Exception as e:
        logger.error("compare_results error: %s", e, exc_info=True)


def register(application: Application) -> None:
    application.add_handler(CommandHandler("html", html_command))
    application.add_handler(CommandHandler("pdf", pdf_command))
    application.add_handler(CallbackQueryHandler(compare_results, pattern="^compare_"))
