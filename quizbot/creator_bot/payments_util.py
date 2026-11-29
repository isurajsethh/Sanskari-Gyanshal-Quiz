"""
Sanskari Gyanshal Quiz — Payment Utilities (Disabled)
"""

from __future__ import annotations

from typing import Optional

from quizbot.shared import config


async def create_payment_link(amount_inr: int, token: str, bot_username: str) -> Optional[dict]:
    return None


def calc_price(plan_key: str, qty: int) -> dict:
    plan = config.PLANS.get(plan_key, {"amount": 0, "days": 30, "label": "Free"})
    return {
        "price": 0,
        "original": 0,
        "discount_pct": 0,
        "days": plan.get("days", 30) * qty,
        "label": plan.get("label", "Free"),
        "qty": qty,
    }
