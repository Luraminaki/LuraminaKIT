"""Calling a module command: argument matching, URL building, replies worded for the user."""

import asyncio
import socket
from typing import TYPE_CHECKING, final

import aiohttp
import pytest
import uvicorn
from aiohttp import web
from aiohttp.test_utils import TestServer

from contractsKIT import ModuleManifest, ParamDescriptor, StandardResponse
from LuraminaKIT.modules.helpers import command_dispatch, req_mngr
from LuraminaKIT.modules.helpers.command_discovery import build_commands
from LuraminaKIT.modules.helpers.command_dispatch import CommandReply
from modulesKIT.modules.helpers.generic_app import generic_create_app
from modulesKIT.modules.tb1.api_views import TB1View
from tests.luraminakit.fakes import cast_session, command_entry

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from modulesKIT.modules.helpers.generic_config import AppConfig

BASE = "http://127.0.0.1"
QUERY = [ParamDescriptor(name="query", required=False)]
TWO_PARAMS = [ParamDescriptor(name="a", required=True), ParamDescriptor(name="b", required=True)]


@final
class RecordingRequest:
    """Stands in for `req_mngr.request`: records the URL, answers a fixed response.

    Attributes:
        routes: Every URL requested.
        response: What every call answers.
    """

    def __init__(self, response: StandardResponse[object]) -> None:
        """Set the answer.

        Args:
            response: What every call answers.
        """
        self.routes: list[str] = []
        self.response: StandardResponse[object] = response

    async def __call__(
        self,
        session: "aiohttp.ClientSession",
        api_route: str,
        timeout: float = 5.0,  # noqa: ASYNC109  # mirrors `req_mngr.request`
    ) -> StandardResponse[object]:
        """Record one call.

        Args:
            session: Ignored.
            api_route: The URL requested.
            timeout: Ignored.

        Returns:
            The fixed response.
        """
        del session, timeout
        self.routes.append(api_route)
        return self.response


def install(
    monkeypatch: pytest.MonkeyPatch, response: StandardResponse[object]
) -> RecordingRequest:
    """Replace `req_mngr.request` with a recorder.

    Args:
        monkeypatch: Undoes the replacement after the test.
        response: What the module answers.

    Returns:
        The recorder.
    """
    recorder = RecordingRequest(response)
    monkeypatch.setattr(req_mngr, "request", recorder)
    return recorder


def match(params: list[ParamDescriptor], words: list[str]) -> dict[str, str]:
    """Run the private positional matcher.

    Args:
        params: Declared parameters.
        words: Words typed by the user.

    Returns:
        Parameter name -> value.
    """
    return command_dispatch._match_params(params, words)  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access


def test_last_param_absorbs_remaining_words() -> None:
    """The last parameter takes every remaining word: `Jade Dragon` stays one name."""
    assert match(TWO_PARAMS, ["1", "2", "3"]) == {"a": "1", "b": "2 3"}


def test_fewer_words_than_params_leaves_the_rest_unset() -> None:
    """A missing argument isn't sent, so the module's 422 names it."""
    assert match(TWO_PARAMS, ["1"]) == {"a": "1"}


def test_no_declared_param_matches_nothing() -> None:
    """Words typed for a command without parameters have nowhere to go."""
    assert match([], ["x"]) == {}


async def test_args_to_a_paramless_command_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    """A command declaring no parameter is called on its bare URL, whatever is typed."""
    recorder = install(monkeypatch, StandardResponse[object].ok("hi"))

    _ = await command_dispatch.process_command(
        cast_session(), BASE, command_entry("quote", module_name="anyquotes"), ["extra", "words"]
    )

    assert recorder.routes == ["http://127.0.0.1:8002/api/anyquotes/quote"]


@pytest.mark.parametrize(
    ("words", "query_string"),
    [
        (["Bahl", "Λ"], "query=Bahl+%CE%9B"),
        (["a&b=c#d"], "query=a%26b%3Dc%23d"),
        (["50%", "off?"], "query=50%25+off%3F"),
    ],
)
async def test_args_are_url_encoded(
    monkeypatch: pytest.MonkeyPatch, words: list[str], query_string: str
) -> None:
    """Non-ASCII and URL metacharacters are escaped: no injected or truncated parameter."""
    recorder = install(monkeypatch, StandardResponse[object].ok("hi"))

    _ = await command_dispatch.process_command(
        cast_session(), BASE, command_entry("tb1.char", params=QUERY), words
    )

    assert recorder.routes == [f"http://127.0.0.1:8002/api/tb1/tb1.char?{query_string}"]


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (
            "pulls: Field required",
            "⚠️ `tb1.r` failed: pulls: Field required -- see `/help path:tb1.r` for usage.",
        ),
        ("", "⚠️ `tb1.r` failed. -- see `/help path:tb1.r` for usage."),
    ],
)
async def test_module_error_reply_names_command_and_help_path(
    monkeypatch: pytest.MonkeyPatch, error: str, text: str
) -> None:
    """A failed command says which one failed, why, and where its usage is; it isn't ok."""
    _ = install(monkeypatch, StandardResponse[object].fail(error))

    reply = await command_dispatch.process_command(cast_session(), BASE, command_entry("tb1.r"), [])

    assert reply == CommandReply(text, ok=False)


@pytest.mark.parametrize(("data", "text"), [("hello", "hello"), (3, "3")])
async def test_success_reply_is_ok_with_the_data_as_text(
    monkeypatch: pytest.MonkeyPatch, data: object, text: str
) -> None:
    """A successful command is ok, its data sent as text."""
    _ = install(monkeypatch, StandardResponse[object].ok(data))

    reply = await command_dispatch.process_command(cast_session(), BASE, command_entry("x"), [])

    assert reply == CommandReply(text, ok=True)


@pytest.fixture(name="tb1_port")
async def fixture_tb1_port(app_config: "AppConfig") -> "AsyncIterator[int]":
    """Serve the real tb1 app on a free loopback port, in this event loop.

    The socket listens before uvicorn starts, so a request made right away waits in the
    backlog instead of being refused: no polling for readiness.

    Args:
        app_config: The shipped configuration.

    Yields:
        The port.
    """
    app = generic_create_app(app_config, TB1View(module_name="tb1", modules_config=app_config))
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, lifespan="off"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        task = asyncio.create_task(server.serve(sockets=[sock]))
        yield sock.getsockname()[1]
        server.should_exit = True
        await task


async def test_422_reaches_the_user_end_to_end(tb1_port: int) -> None:
    """FastAPI's validation error of a real module reaches the user as `param: problem`."""
    async with aiohttp.ClientSession() as session:
        manifest = await req_mngr.request(session, f"{BASE}:{tb1_port}/api/tb1/url-list")
        commands = build_commands(tb1_port, ModuleManifest.model_validate(manifest.data))

        reply = await command_dispatch.process_command(
            session, BASE, commands["tb1.r"], ["10", "maybe", "B"]
        )

    assert not reply.ok
    assert reply.text.startswith("⚠️ `tb1.utils.roll` failed: pof: Input should be a valid boolean")
    assert reply.text.endswith("-- see `/help path:tb1.utils.roll` for usage.")


async def chart(_request: web.Request) -> web.Response:
    """Serve a companion image, named by `Content-Disposition`.

    Args:
        _request: Ignored.

    Returns:
        The image bytes.
    """
    return web.Response(
        body=b"png", headers={"Content-Disposition": 'attachment; filename="chart.png"'}
    )


async def test_fetch_attachments_skips_failed_ones() -> None:
    """Of two attachments, the one that fails is left out; the other still comes."""
    app = web.Application()
    _ = app.router.add_get("/api/tb1/ok", chart)
    async with TestServer(app) as server:
        command = command_entry("tb1.x", attachment_paths=["/ok", "/missing"]).model_copy(
            update={"port": server.port}
        )
        async with aiohttp.ClientSession() as session:
            fetched = await command_dispatch.fetch_attachments(session, BASE, command)

    assert fetched == [(b"png", "chart.png")]
