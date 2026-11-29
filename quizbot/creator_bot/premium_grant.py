"""
Sanskari Gyanshal Quiz — Access Grant Helper (Owner Unlocked)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from quizbot.shared.utils import grant_premium

IST_OFFSET = timedelta(hours=5, minutes=30)


async def grant_and_notify(user_id: int, days: int = 3650) -> str:
    await grant_premium(user_id, days)
    expiry_utc = datetime.now(timezone.utc) + timedelta(days=days)
    expiry_ist = expiry_utc + IST_OFFSET
    return expiry_ist.strftime("%d-%b-%Y %I:%M %p")
