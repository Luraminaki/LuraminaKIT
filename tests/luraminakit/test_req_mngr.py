"""HTTP calls to the modules, against a real local server."""

import asyncio
from typing import TYPE_CHECKING

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from contractsKIT import StatusFunction
from LuraminaKIT.modules.helpers import req_mngr

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from aiohttp.test_utils import BaseTestServer


async def ok(_request: web.Request) -> web.Response:
    """Answer a successful `StandardResponse`.

    Args:
        _request: Ignored.

    Returns:
        The response.
    """
    return web.json_response({"status": "SUCCESS", "data": "hello", "error": ""})


async def invalid_argument(_request: web.Request) -> web.Response:
    """Answer like FastAPI does on a missing query parameter.

    Args:
        _request: Ignored.

    Returns:
        The 422 response.
    """
    detail = [{"loc": ["query", "prompt"], "msg": "Field required", "type": "missing"}]
    return web.json_response({"detail": detail}, status=422)


async def slow(_request: web.Request) -> web.Response:
    """Answer after the client gave up.

    Args:
        _request: Ignored.

    Returns:
        The late response.
    """
    await asyncio.sleep(2)
    return web.json_response({})


@pytest.fixture(name="server")
async def fixture_server() -> "AsyncIterator[BaseTestServer]":
    """Serve the three routes on a free local port.

    Yields:
        The running server.
    """
    app = web.Application()
    _ = app.router.add_get("/ok", ok)
    _ = app.router.add_get("/invalid", invalid_argument)
    _ = app.router.add_get("/slow", slow)
    async with TestServer(app) as running:
        yield running


@pytest.mark.parametrize(
    ("path", "seconds", "error"),
    [
        ("/invalid", 5.0, "prompt: Field required"),
        ("/slow", 0.2, "no answer within 0.2s"),
        ("/missing", 5.0, "HTTP 404"),
    ],
)
async def test_failures_are_worded_for_the_user(
    server: "BaseTestServer", path: str, seconds: float, error: str
) -> None:
    """A bad argument, a slow module and a wrong route each say what happened."""
    async with aiohttp.ClientSession() as session:
        resp = await req_mngr.request(session, str(server.make_url(path)), timeout=seconds)

    assert resp.status == StatusFunction.ERROR
    assert resp.error == error


async def test_success_is_parsed(server: "BaseTestServer") -> None:
    """A module's `StandardResponse` comes back as is."""
    async with aiohttp.ClientSession() as session:
        resp = await req_mngr.request(session, str(server.make_url("/ok")))

    assert resp.status == StatusFunction.SUCCESS
    assert resp.data == "hello"


async def test_unreachable_module_is_named_as_such() -> None:
    """Nothing listening on the port: the error says the module is unreachable."""
    async with aiohttp.ClientSession() as session:
        resp = await req_mngr.request(session, "http://127.0.0.1:9/api/x")

    assert resp.error.startswith("module unreachable")


@pytest.mark.parametrize("body", [b"not json", b'{"detail": "oops"}', b'{"detail": [{"loc": []}]}'])
def test_unexpected_422_body_gives_a_generic_message(body: bytes) -> None:
    """A 422 body that isn't FastAPI's shape still reads as a plain message."""
    assert req_mngr._validation_message(body) == "invalid arguments"  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access
