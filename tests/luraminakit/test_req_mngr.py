"""HTTP calls to the modules, against a real local server."""

import asyncio
import socket
from typing import TYPE_CHECKING

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from contractsKIT.envelope import StatusFunction
from LuraminaKIT.modules.helpers import req_mngr

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from aiohttp.test_utils import BaseTestServer


def validation_error(*locs: list[str]) -> web.Response:
    """Answer like FastAPI does on invalid query parameters.

    Args:
        *locs: `loc` of each invalid parameter.

    Returns:
        The 422 response.
    """
    detail = [{"loc": loc, "msg": "Field required", "type": "missing"} for loc in locs]
    return web.json_response({"detail": detail}, status=422)


async def ok(_request: web.Request) -> web.Response:
    """Answer a successful `StandardResponse`.

    Args:
        _request: Ignored.

    Returns:
        The response.
    """
    return web.json_response({"status": "SUCCESS", "data": "hello", "error": ""})


async def invalid_argument(_request: web.Request) -> web.Response:
    """Answer one missing query parameter.

    Args:
        _request: Ignored.

    Returns:
        The 422 response.
    """
    return validation_error(["query", "prompt"])


async def two_invalid(_request: web.Request) -> web.Response:
    """Answer two invalid parameters, and one entry without location.

    Args:
        _request: Ignored.

    Returns:
        The 422 response.
    """
    return validation_error(["query", "pulls"], [], ["query", "base"])


async def not_standard(_request: web.Request) -> web.Response:
    """Answer HTTP 200 with a body that isn't a `StandardResponse`.

    Args:
        _request: Ignored.

    Returns:
        The response.
    """
    return web.json_response({"hello": "world"})


async def named_file(_request: web.Request) -> web.Response:
    """Serve bytes named by `Content-Disposition`.

    Args:
        _request: Ignored.

    Returns:
        The file.
    """
    return web.Response(body=b"png", headers={"Content-Disposition": 'inline; filename="a.png"'})


async def plain_file(_request: web.Request) -> web.Response:
    """Serve bytes without a file name.

    Args:
        _request: Ignored.

    Returns:
        The file.
    """
    return web.Response(body=b"raw")


async def slow(_request: web.Request) -> web.Response:
    """Never answer before the client gives up.

    Args:
        _request: Ignored.

    Returns:
        Nothing in practice: the handler is cancelled when the server stops.
    """
    _ = await asyncio.Event().wait()  # never set: no timing race with the client
    return web.json_response({})


@pytest.fixture(name="server")
async def fixture_server() -> "AsyncIterator[BaseTestServer]":
    """Serve the test routes on a free local port.

    Yields:
        The running server.
    """
    app = web.Application()
    routes = {
        "/ok": ok,
        "/invalid": invalid_argument,
        "/two-invalid": two_invalid,
        "/not-standard": not_standard,
        "/files/chart": named_file,
        "/files/flow.png": plain_file,
        "/slow": slow,
    }
    for path, handler in routes.items():
        _ = app.router.add_get(path, handler)
    async with TestServer(app) as running:
        yield running


@pytest.mark.parametrize(
    ("path", "seconds", "error"),
    [
        ("/invalid", 5.0, "prompt: Field required"),
        ("/two-invalid", 5.0, "pulls: Field required; base: Field required"),
        ("/slow", 0.1, "no answer within 0.1s"),
        ("/missing", 5.0, "HTTP 404"),
        ("/not-standard", 5.0, "the module sent an invalid response"),
    ],
)
async def test_failures_are_worded_for_the_user(
    server: "BaseTestServer", path: str, seconds: float, error: str
) -> None:
    """Bad arguments, a slow module, a wrong route, a broken body: each says what happened."""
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


def free_port() -> int:
    """Find a loopback port nothing listens on.

    Returns:
        A port that was just bound, then released.
    """
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


async def test_unreachable_module_is_named_as_such() -> None:
    """Nothing listening on the port: the error says the module is unreachable."""
    async with aiohttp.ClientSession() as session:
        resp = await req_mngr.request(session, f"http://127.0.0.1:{free_port()}/api/x")

    assert resp.error == "module unreachable (ClientConnectorError)"


@pytest.mark.parametrize("body", [b"not json", b'{"detail": "oops"}', b'{"detail": [{"loc": []}]}'])
def test_unexpected_422_body_gives_a_generic_message(body: bytes) -> None:
    """A 422 body that isn't FastAPI's shape still reads as a plain message."""
    assert req_mngr._validation_message(body) == "invalid arguments"  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access


@pytest.mark.parametrize(
    ("path", "expected"),
    [("/files/chart", (b"png", "a.png")), ("/files/flow.png", (b"raw", "flow.png"))],
)
async def test_request_bytes_names_the_file(
    server: "BaseTestServer", path: str, expected: tuple[bytes, str]
) -> None:
    """The name comes from `Content-Disposition`, else from the URL's last segment."""
    async with aiohttp.ClientSession() as session:
        fetched = await req_mngr.request_bytes(session, str(server.make_url(path)))

    assert fetched == expected


@pytest.mark.parametrize(("path", "seconds"), [("/missing", 5.0), ("/slow", 0.1)])
async def test_request_bytes_failure_is_none(
    server: "BaseTestServer", path: str, seconds: float
) -> None:
    """A wrong route or a slow module gives no attachment, not an exception."""
    async with aiohttp.ClientSession() as session:
        fetched = await req_mngr.request_bytes(session, str(server.make_url(path)), timeout=seconds)

    assert fetched is None


async def test_request_bytes_unreachable_is_none() -> None:
    """Nothing listening: no attachment, not an exception."""
    async with aiohttp.ClientSession() as session:
        fetched = await req_mngr.request_bytes(session, f"http://127.0.0.1:{free_port()}/x")

    assert fetched is None
