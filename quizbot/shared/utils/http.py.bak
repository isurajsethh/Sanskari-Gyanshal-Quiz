import inspect
from typing import Any


async def close_session(session: Any = None) -> None:
    if session is None:
        return
    for method_name in ("close", "aclose"):
        method = getattr(session, method_name, None)
        if callable(method):
            result = method()
            if inspect.isawaitable(result):
                await result
            break
            