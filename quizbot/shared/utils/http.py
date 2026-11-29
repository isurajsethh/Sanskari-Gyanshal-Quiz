import asyncio
import inspect
import json
from typing import Any

import aiohttp


def get_session(
    timeout: float = 30.0,
    headers: dict[str, str] | None = None,
    **kwargs: Any,
) -> aiohttp.ClientSession:
    client_timeout = (
        timeout
        if isinstance(timeout, aiohttp.ClientTimeout)
        else aiohttp.ClientTimeout(total=timeout)
    )
    return aiohttp.ClientSession(
        headers=headers,
        timeout=client_timeout,
        **kwargs,
    )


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


async def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_data: Any = None,
    data: Any = None,
    timeout: float = 30.0,
    retries: int = 2,
    session: aiohttp.ClientSession | None = None,
) -> Any:
    own_session = session is None
    client = session if session is not None else get_session(timeout=timeout, headers=headers)
    last_error: Exception | None = None

    try:
        for attempt in range(retries + 1):
            try:
                req_kwargs: dict[str, Any] = {
                    "params": params,
                    "timeout": aiohttp.ClientTimeout(total=timeout),
                }
                if headers is not None and not own_session:
                    req_kwargs["headers"] = headers
                if json_data is not None:
                    req_kwargs["json"] = json_data
                if data is not None:
                    req_kwargs["data"] = data

                async with client.request(method.upper(), url, **req_kwargs) as resp:
                    resp.raise_for_status()
                    text = await resp.text()
                    if not text.strip():
                        return {}
                    try:
                        return json.loads(text)
                    except json.JSONDecodeError:
                        return text
            except Exception as exc:
                last_error = exc
                if attempt < retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
                else:
                    raise
    finally:
        if own_session:
            await close_session(client)

    if last_error is not None:
        raise last_error
    return {}


async def fetch_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 30.0,
    retries: int = 2,
    session: aiohttp.ClientSession | None = None,
) -> Any:
    return await request_json(
        "GET",
        url,
        headers=headers,
        params=params,
        timeout=timeout,
        retries=retries,
        session=session,
    )


async def post_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_data: Any = None,
    data: Any = None,
    timeout: float = 30.0,
    retries: int = 2,
    session: aiohttp.ClientSession | None = None,
) -> Any:
    return await request_json(
        "POST",
        url,
        headers=headers,
        params=params,
        json_data=json_data,
        data=data,
        timeout=timeout,
        retries=retries,
        session=session,
    )