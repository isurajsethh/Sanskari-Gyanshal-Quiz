"""
Sanskari Gyanshal Quiz — Live Question Translation (Owner Only)
"""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler, ContextTypes

from quizbot.shared import config

from ..state import translation_mgr
from ..telegram_utils import safe_send_message

logger = logging.getLogger(__name__)

SUPPORTED_LANGS = {
    "en": "English", "hi": "Hindi", "es": "Spanish", "fr": "French",
    "de": "German", "it": "Italian", "pt": "Portuguese", "ru": "Russian",
    "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "ar": "Arabic",
    "bn": "Bengali", "te": "Telugu", "ta": "Tamil", "mr": "Marathi",
    "gu": "Gujarati", "pa": "Punjabi", "ur": "Urdu",
}


def _is_owner(user_id: int | None) -> bool:
    return user_id is not None and user_id == config.OWNER_ID


async def trans_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.message.chat_id
    try:
        user_id = update.message.from_user.id if update.message.from_user else None
        if not _is_owner(user_id):
            return

        if not ctx.args:
            cur = translation_mgr.get_language(chat_id)
            if cur:
                translation_mgr.set_language(chat_id, None)
                await safe_send_message(ctx, chat_id, f"❌ Translation DISABLED (was: {SUPPORTED_LANGS.get(cur, cur)})")
            else:
                codes = ", ".join(f"<code>{c}</code>" for c in ("hi", "es", "fr", "de", "bn", "te", "ta", "mr"))
                await safe_send_message(
                    ctx, chat_id, f"\U0001F310 Translation is OFF.\n\nUse <code>/trans CODE</code>\nAvailable: {codes}",
                    parse_mode=ParseMode.HTML,
                )
            return

        lang = ctx.args[0].lower()
        if lang not in SUPPORTED_LANGS:
            await safe_send_message(ctx, chat_id, f"❌ Unsupported: {lang}")
            return

        translation_mgr.set_language(chat_id, lang)
        await safe_send_message(ctx, chat_id, f"\U0001F310 Translation ON → {SUPPORTED_LANGS[lang]}")
    except Exception as e:
        logger.error("trans_command error: %s", e)


def register(application: Application) -> None:
    application.add_handler(CommandHandler("trans", trans_command))
