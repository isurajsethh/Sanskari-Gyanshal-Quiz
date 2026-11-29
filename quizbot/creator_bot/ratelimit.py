"""
Sanskari Gyanshal Quiz — Owner-Only Rate Limiter Pass-Through
"""

from __future__ import annotations

import functools
import logging
from typing import Awaitable, Callable

from pyrogram.types import Message

from quizbot.shared import config

logger = logging.getLogger(__name__)

Handler = Callable[..., Awaitable[None]]


def ratelimit(bucket: str = "default") -> Callable[[Handler], Handler]:
    def decorator(fn: Handler) -> Handler:
        @functools.wraps(fn)
        async def wrapper(client, message: Message, *args, **kwargs):
            user = message.from_user
            if user is None or user.id != config.OWNER_ID:
                return None
            return await fn(client, message, *args, **kwargs)

        return wrapper

    return decorator
