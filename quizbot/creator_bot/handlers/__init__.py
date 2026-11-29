"""
Sanskari Gyanshal Quiz — Creator Bot Handlers Registration
"""

from __future__ import annotations

from pyrogram import Client

from . import (
    admin,
    ai_keys,
    auth,
    batches,
    file_import,  # noqa: F401
    inline,
    quiz_creation,
    quiz_editing,
    quiz_management,
    reports,
    settings,
)

__all__ = ["register"]


def register(app: Client) -> None:
    admin.register(app)
    auth.register(app)
    ai_keys.register(app)
    settings.register(app)
    quiz_management.register(app)
    batches.register(app)
    reports.register(app)
    quiz_editing.register(app)
    quiz_creation.register(app)
    inline.register(app)
