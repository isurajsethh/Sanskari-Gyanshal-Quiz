from typing import Any


async def send_rich_or_fallback(
    client: Any = None,
    chat_id: int | str | None = None,
    text: str = "",
    reply_markup: Any = None,
    **kwargs: Any,
) -> Any:
    if client is None or chat_id is None:
        return None
    try:
        return await client.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            **kwargs,
        )
    except Exception:
        kwargs.pop("parse_mode", None)
        return await client.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            **kwargs,
        )