"""
Sanskari Gyanshal Quiz — Runner Bot Handlers Registration
"""

from __future__ import annotations

from telegram.ext import Application

from . import (
    admin_2,
    ai_quiz,
    mix,
    pdf_quiz,
    poll_quiz,
    quiz_play,
    reports_2,
    scheduling,
    setup_wizard,
    translation,
)

__all__ = ["register"]


def register(application: Application) -> None:
    admin_2.register(application)
    quiz_play.register(application)
    setup_wizard.register(application)
    poll_quiz.register(application)
    ai_quiz.register(application)
    pdf_quiz.register(application)
    mix.register(application)
    scheduling.register(application)
    reports_2.register(application)
    translation.register(application)
