#!/usr/bin/env python3
"""HTTP calls from the bot to the modulesKIT services, with user-readable failures.

Every failure becomes a failed `StandardResponse` whose error the bot can show as is:
a wrong argument names the parameter and the problem (FastAPI's 422 details), a slow
module says how long it was given, an unreachable one says so.

Created on Tue Mar 26 11:23:51 2024

@author: Luraminaki
"""

import logging
from http import HTTPStatus

import aiohttp
import pydantic
from pydantic import BaseModel

from contractsKIT.envelope import StandardResponse

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 5.0


class _InvalidParam(BaseModel):
    """One entry of FastAPI's 422 `detail`: where the problem is, and what it is.

    Attributes:
        loc: Path to the invalid value, e.g. `["query", "prompt"]`.
        msg: The problem, e.g. `"Field required"`.
    """

    loc: list[str | int]
    msg: str


class _ValidationErrorBody(BaseModel):
    """FastAPI's 422 response body.

    Attributes:
        detail: One entry per invalid parameter.
    """

    detail: list[_InvalidParam]


def _validation_message(body: bytes) -> str:
    """Turn FastAPI's 422 body into `param: problem` lines.

    Args:
        body: Response body, `{"detail": [{"loc": [...], "msg": ...}, ...]}`.

    Returns:
        One `param: problem` per invalid parameter, or a generic message if the body
        isn't FastAPI's shape.
    """
    try:  # the body comes from another process: its shape is outside our control
        parsed = _ValidationErrorBody.model_validate_json(body)
    except pydantic.ValidationError:
        return "invalid arguments"
    lines = [f"{param.loc[-1]}: {param.msg}" for param in parsed.detail if param.loc]
    return "; ".join(lines) or "invalid arguments"


def _failure(api_route: str, error: str) -> StandardResponse[object]:
    """Log a failed call and wrap its error.

    Args:
        api_route: The URL called.
        error: What went wrong, worded for the user.

    Returns:
        A failed `StandardResponse` carrying `error`.
    """
    logger.error("Request failed: %s -- %s", api_route, error)
    return StandardResponse[object].fail(error)


async def request(
    session: aiohttp.ClientSession,
    api_route: str,
    # aiohttp's own ClientTimeout is the idiomatic way to bound an aiohttp request.
    timeout: float = DEFAULT_TIMEOUT_SECONDS,  # noqa: ASYNC109 -- see above
) -> StandardResponse[object]:
    """Issue a GET request against a modulesKIT route and parse its `StandardResponse`.

    Args:
        session: Shared `aiohttp.ClientSession` (see `DiscordClient.http_session`).
        api_route: Full URL to request.
        timeout: Request timeout in seconds -- see `contractsKIT.RouteDescriptor.timeout`.

    Returns:
        The module's response, or a failed one whose error is readable by a user.
    """
    try:
        async with session.get(api_route, timeout=aiohttp.ClientTimeout(timeout)) as response:
            status = response.status
            body = await response.read()
    except TimeoutError:
        return _failure(api_route, f"no answer within {timeout:g}s")
    except aiohttp.ClientError as err:
        return _failure(api_route, f"module unreachable ({type(err).__name__})")

    if status == HTTPStatus.UNPROCESSABLE_ENTITY:
        return _failure(api_route, _validation_message(body))
    if status != HTTPStatus.OK:
        return _failure(api_route, f"HTTP {status}")
    try:
        return StandardResponse[object].model_validate_json(body)
    except pydantic.ValidationError as err:
        logger.error("Invalid response from %s -- %s", api_route, err)
        return StandardResponse[object].fail("the module sent an invalid response")


async def request_bytes(
    session: aiohttp.ClientSession,
    api_route: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,  # noqa: ASYNC109 -- see `request`
) -> tuple[bytes, str] | None:
    """Issue a GET request against a modulesKIT route and return its raw response body.

    Unlike `request`, this doesn't parse the body as a `StandardResponse` -- for
    routes that serve raw file bytes (e.g. a flowchart image) rather than JSON, such
    as a route advertised via a command's `attachment_paths`.

    Args:
        session: Shared `aiohttp.ClientSession` (see `DiscordClient.http_session`).
        api_route: Full URL to request.
        timeout: Request timeout in seconds.

    Returns:
        `(content, filename)` -- `filename` comes from the response's
        `Content-Disposition` header if the server set one (modulesKIT's
        `FileResponse(path, filename=...)` does), falling back to the URL's own
        last path segment otherwise. `None` if the request failed (logged).
    """
    try:
        async with session.get(api_route, timeout=aiohttp.ClientTimeout(timeout)) as response:
            if response.status != HTTPStatus.OK:
                logger.error("Attachment request failed: %s -- HTTP %s", api_route, response.status)
                return None
            content = await response.read()
            disposition = response.content_disposition
    except (TimeoutError, aiohttp.ClientError) as err:
        logger.error("Attachment request failed: %s -- %r", api_route, err)
        return None

    filename = (
        disposition.filename
        if disposition and disposition.filename
        else api_route.rsplit("/", 1)[-1]
    )
    return content, filename
